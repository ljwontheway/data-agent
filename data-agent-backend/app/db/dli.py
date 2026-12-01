"""Huawei Cloud DLI (Data Lake Insight) connector.

Uses official SDK with AK/SK signing, or a pre-configured DLI_TOKEN for REST calls.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

import httpx
from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkcore.exceptions import exceptions as hw_exceptions
from huaweicloudsdkdli.v1 import (
    CreateSqlJobRequest,
    CreateSqlJobRequestBody,
    DliClient,
    ExportSqlJobResultRequest,
    ExportSqlJobResultRequestBody,
    PreviewSqlJobResultRequest,
    ShowSqlJobStatusRequest,
)
from huaweicloudsdkdli.v1.region.dli_region import DliRegion
from loguru import logger

from app.config import settings

_PLACEHOLDER_VALUES = frozenset({"", "your_project_id", "your_ak", "your_sk"})
_TERMINAL_STATUSES = frozenset({"FINISHED", "FAILED", "CANCELLED"})
_PREVIEW_MAX_ROWS = 1000


@dataclass
class DLIQueryResult:
    rows: list[list[Any]]
    columns: list[str]
    result_count: int
    truncated: bool
    job_id: str | None = None


def _parse_schema(schema: list[Any] | None) -> list[str]:
    """Parse DLI schema: [{\"col_a\": \"int\"}, {\"col_b\": \"string\"}] -> [\"col_a\", \"col_b\"]."""
    if not schema:
        return []
    columns: list[str] = []
    for item in schema:
        if isinstance(item, dict):
            columns.extend(item.keys())
            continue
        if hasattr(item, "to_dict"):
            data = item.to_dict()
            if isinstance(data, dict):
                columns.extend(data.keys())
    return columns


class DLIClient:
    """DLI SQL job client via Huawei Cloud SDK (AK/SK) or REST (pre-issued token)."""

    def __init__(self):
        self.endpoint = (settings.DLI_ENDPOINT or "").rstrip("/")
        self.project_id = settings.DLI_PROJECT_ID or ""
        self.ak = settings.DLI_AK or ""
        self.sk = settings.DLI_SK or ""
        self.queue_name = settings.DLI_QUEUE_NAME or "default"
        self.database = settings.DLI_DATABASE or "default"
        self.region = self._resolve_region()
        self._sdk_client: DliClient | None = None

    def _resolve_region(self) -> str:
        if settings.DLI_REGION:
            return settings.DLI_REGION
        match = re.search(r"dli\.([^.]+)\.myhuaweicloud", self.endpoint)
        return match.group(1) if match else "cn-north-4"

    def _resolve_obs_endpoint(self) -> str:
        if settings.OBS_ENDPOINT:
            return settings.OBS_ENDPOINT.rstrip("/")
        return f"https://obs.{self.region}.myhuaweicloud.com"

    def _validate_config(self) -> None:
        if not self.endpoint:
            raise RuntimeError("DLI_ENDPOINT 未配置")
        if not self.project_id or self.project_id in _PLACEHOLDER_VALUES:
            raise RuntimeError(
                "DLI_PROJECT_ID 未配置或为占位符，请在 .env 中设置真实的华为云项目 ID"
            )
        if settings.DLI_TOKEN:
            return
        if not self.ak or self.ak in _PLACEHOLDER_VALUES:
            raise RuntimeError("DLI_AK 未配置，请在 .env 中设置 DLI_AK 或配置 DLI_TOKEN")
        if not self.sk or self.sk in _PLACEHOLDER_VALUES:
            raise RuntimeError("DLI_SK 未配置，请在 .env 中设置 DLI_SK 或配置 DLI_TOKEN")

    def _use_token_auth(self) -> bool:
        return bool(settings.DLI_TOKEN)

    def _get_sdk_client(self) -> DliClient:
        if self._sdk_client is None:
            self._validate_config()
            credentials = BasicCredentials(self.ak, self.sk, self.project_id)
            builder = (
                DliClient.new_builder()
                .with_credentials(credentials)
                .with_region(DliRegion.value_of(self.region))
            )
            if self.endpoint:
                builder = builder.with_endpoint(self.endpoint)
            self._sdk_client = builder.build()
        return self._sdk_client

    def _get_token_headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Auth-Token": settings.DLI_TOKEN,
        }

    def submit_sql_job(self, sql: str) -> dict[str, Any]:
        """Submit a SQL job to DLI and return the job info."""
        logger.info(
            "Submitting DLI SQL job to queue={}, db={}\n{}",
            self.queue_name,
            self.database,
            sql,
        )
        if self._use_token_auth():
            return self._submit_sql_job_rest(sql)
        return self._submit_sql_job_sdk(sql)

    def _submit_sql_job_sdk(self, sql: str) -> dict[str, Any]:
        body = CreateSqlJobRequestBody(
            sql=sql,
            currentdb=self.database,
            queue_name=self.queue_name,
        )
        request = CreateSqlJobRequest(body=body)
        try:
            response = self._get_sdk_client().create_sql_job(request)
        except hw_exceptions.ClientRequestException as exc:
            if exc.status_code == 401:
                raise RuntimeError(
                    "DLI 认证失败 (401)：请检查 DLI_AK / DLI_SK / DLI_PROJECT_ID 是否正确，"
                    "并确认该 AK 已授予 DLI 相关权限（如 dli:queue:submitJob）"
                ) from exc
            raise RuntimeError(
                f"DLI 提交作业失败 ({exc.status_code}): {exc.error_msg or exc.error_code}"
            ) from exc
        return response.to_dict()

    def _submit_sql_job_rest(self, sql: str) -> dict[str, Any]:
        url = f"{self.endpoint}/v1.0/{self.project_id}/jobs/submit-job"
        body = {
            "currentdb": self.database,
            "queue_name": self.queue_name,
            "sql": sql,
        }
        resp = httpx.post(url, json=body, headers=self._get_token_headers(), timeout=30)
        if resp.status_code >= 400:
            raise RuntimeError(
                f"DLI 提交作业失败 ({resp.status_code}): {resp.text[:500]}"
            )
        return resp.json()

    def _fetch_job_status_once(self, job_id: str) -> dict[str, Any]:
        if self._use_token_auth():
            url = f"{self.endpoint}/v1.0/{self.project_id}/jobs/{job_id}/status"
            resp = httpx.get(url, headers=self._get_token_headers(), timeout=30)
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"DLI 查询作业状态失败 ({resp.status_code}): {resp.text[:500]}"
                )
            return resp.json()

        request = ShowSqlJobStatusRequest(job_id=job_id)
        try:
            response = self._get_sdk_client().show_sql_job_status(request)
        except hw_exceptions.ClientRequestException as exc:
            raise RuntimeError(
                f"DLI 查询作业状态失败 ({exc.status_code}): {exc.error_msg or exc.error_code}"
            ) from exc
        return response.to_dict()

    def _poll_job_status(
        self, job_id: str, poll_interval: float = 2.0, max_wait: float = 300.0
    ) -> dict[str, Any]:
        elapsed = 0.0
        while elapsed < max_wait:
            data = self._fetch_job_status_once(job_id)
            status = data.get("status", "")
            if status in _TERMINAL_STATUSES:
                return data
            time.sleep(poll_interval)
            elapsed += poll_interval
        raise TimeoutError(f"DLI job {job_id} timed out after {max_wait}s")

    def get_job_status(self, job_id: str) -> dict[str, Any]:
        """Query job status until terminal state or timeout."""
        return self._poll_job_status(job_id)

    def _preview_job_result(self, job_id: str) -> dict[str, Any]:
        if self._use_token_auth():
            url = (
                f"{self.endpoint}/v1.0/{self.project_id}/jobs/{job_id}/preview"
                f"?queue-name={self.queue_name}&page-size={_PREVIEW_MAX_ROWS}"
            )
            resp = httpx.get(url, headers=self._get_token_headers(), timeout=60)
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"DLI 获取作业结果失败 ({resp.status_code}): {resp.text[:500]}"
                )
            return resp.json()

        request = PreviewSqlJobResultRequest(
            job_id=job_id,
            queue_name=self.queue_name,
        )
        try:
            response = self._get_sdk_client().preview_sql_job_result(request)
        except hw_exceptions.ClientRequestException as exc:
            raise RuntimeError(
                f"DLI 获取作业结果失败 ({exc.status_code}): {exc.error_msg or exc.error_code}"
            ) from exc
        return response.to_dict()

    def _export_job_result_to_obs(self, job_id: str, obs_path: str) -> str:
        """Export query result to OBS; returns export job id."""
        body = ExportSqlJobResultRequestBody(
            data_path=obs_path,
            data_type="csv",
            queue_name=self.queue_name,
            export_mode="Overwrite",
            with_column_header=True,
            limit_num=0,
            encoding_type="utf-8",
        )
        request = ExportSqlJobResultRequest(job_id=job_id, body=body)
        try:
            response = self._get_sdk_client().export_sql_job_result(request)
        except hw_exceptions.ClientRequestException as exc:
            raise RuntimeError(
                f"DLI 导出结果到 OBS 失败 ({exc.status_code}): {exc.error_msg or exc.error_code}"
            ) from exc
        export_job_id = response.job_id
        if not export_job_id:
            raise RuntimeError(f"DLI 导出作业未返回 job_id: {response.to_dict()}")
        logger.info(f"DLI export job submitted: query_job={job_id}, export_job={export_job_id}, path={obs_path}")
        return export_job_id

    def _resolve_export_obs_path(self, status: dict[str, Any], query_job_id: str) -> str:
        result_path = (status.get("result_path") or "").strip()
        if result_path.startswith("obs://"):
            return result_path.rstrip("/")
        base = (settings.DLI_EXPORT_OBS_PATH or "").strip()
        if not base:
            raise RuntimeError(
                f"DLI 查询结果共 {status.get('result_count', 0)} 条，超过 preview 上限 {_PREVIEW_MAX_ROWS} 条。"
                "请在 .env 配置 DLI_EXPORT_OBS_PATH（如 obs://your-bucket/dli-export），"
                "或在 DLI 控制台开启作业桶自动写入 result_path。"
            )
        from app.db.dli_obs import make_export_obs_path

        return make_export_obs_path(base, query_job_id)

    def _fetch_full_result_from_obs(
        self, query_job_id: str, status: dict[str, Any]
    ) -> tuple[list[list[Any]], list[str]]:
        from app.db.dli_obs import read_csv_rows_from_obs

        obs_path = self._resolve_export_obs_path(status, query_job_id)
        result_path = (status.get("result_path") or "").strip()

        if not result_path.startswith("obs://"):
            export_job_id = self._export_job_result_to_obs(query_job_id, obs_path)
            export_status = self._poll_job_status(export_job_id, max_wait=600.0)
            if export_status.get("status") != "FINISHED":
                message = export_status.get("message") or export_status
                raise RuntimeError(f"DLI 导出作业失败: {message}")
            read_path = obs_path
        else:
            read_path = obs_path

        return read_csv_rows_from_obs(read_path)

    def execute_sql(self, sql: str, *, for_export: bool = False) -> DLIQueryResult:
        """Submit SQL, wait for result. Preview capped at 1000 rows unless for_export=True."""
        submit_result = self.submit_sql_job(sql)

        if submit_result.get("rows") is not None:
            columns = _parse_schema(submit_result.get("schema"))
            rows = submit_result.get("rows", [])
            return DLIQueryResult(
                rows=rows,
                columns=columns,
                result_count=len(rows),
                truncated=False,
                job_id=submit_result.get("job_id"),
            )

        job_id = submit_result.get("job_id", "")
        if not job_id:
            raise RuntimeError(f"DLI submit failed: {submit_result}")

        status_result = self._poll_job_status(job_id)
        if status_result.get("status") != "FINISHED":
            message = status_result.get("message") or status_result
            raise RuntimeError(f"DLI job failed: {message}")

        result_count = int(status_result.get("result_count") or 0)
        job_type = (status_result.get("job_type") or "").upper()

        if for_export and result_count > _PREVIEW_MAX_ROWS and job_type == "QUERY":
            rows, columns = self._fetch_full_result_from_obs(job_id, status_result)
            return DLIQueryResult(
                rows=rows,
                columns=columns,
                result_count=result_count,
                truncated=False,
                job_id=job_id,
            )

        preview = self._preview_job_result(job_id)
        columns = _parse_schema(preview.get("schema"))
        rows = preview.get("rows", [])
        preview_count = len(rows)
        truncated = result_count > preview_count if result_count else preview_count >= _PREVIEW_MAX_ROWS

        return DLIQueryResult(
            rows=rows,
            columns=columns,
            result_count=result_count or preview_count,
            truncated=truncated,
            job_id=job_id,
        )


_dli_client: DLIClient | None = None


def get_dli_client() -> DLIClient:
    global _dli_client
    if _dli_client is None:
        _dli_client = DLIClient()
    return _dli_client


def reset_dli_client() -> None:
    """Clear cached client (e.g. after config reload)."""
    global _dli_client
    _dli_client = None
