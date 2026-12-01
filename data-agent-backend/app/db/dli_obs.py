"""Huawei OBS helpers for reading DLI exported query results."""

from __future__ import annotations

import io
import uuid
from typing import Any

import pandas as pd
from loguru import logger
from obs import ObsClient

from app.config import settings


def parse_obs_uri(uri: str) -> tuple[str, str]:
    """Parse obs://bucket/prefix into (bucket, prefix)."""
    if not uri or not uri.startswith("obs://"):
        raise ValueError(f"无效的 OBS 路径: {uri}")
    path = uri[6:]
    slash = path.find("/")
    if slash < 0:
        return path, ""
    return path[:slash], path[slash + 1 :].rstrip("/")


def build_obs_client() -> ObsClient:
    region = settings.DLI_REGION or "cn-east-3"
    endpoint = settings.OBS_ENDPOINT or f"https://obs.{region}.myhuaweicloud.com"
    return ObsClient(
        access_key_id=settings.DLI_AK,
        secret_access_key=settings.DLI_SK,
        server=endpoint,
    )


def make_export_obs_path(base_path: str, job_id: str) -> str:
    """Build a unique OBS folder path for one export job."""
    base = base_path.rstrip("/")
    return f"{base}/{job_id}-{uuid.uuid4().hex[:8]}"


def read_csv_rows_from_obs(obs_path: str) -> tuple[list[list[Any]], list[str]]:
    """Download CSV files under an OBS prefix and return (rows, columns)."""
    bucket, prefix = parse_obs_uri(obs_path)
    client = build_obs_client()
    frames: list[pd.DataFrame] = []

    marker = None
    while True:
        resp = client.listObjects(bucket, prefix=prefix, marker=marker)
        if resp.status >= 300:
            raise RuntimeError(f"OBS 列举对象失败 ({resp.status}): {resp.reason}")
        contents = resp.body.contents or []
        for obj in contents:
            key = obj.key
            if not key.lower().endswith(".csv"):
                continue
            obj_resp = client.getObject(bucket, key)
            if obj_resp.status >= 300:
                raise RuntimeError(f"OBS 下载失败 ({obj_resp.status}): {key}")
            raw = obj_resp.body.response.read()
            frames.append(pd.read_csv(io.BytesIO(raw)))

        if not resp.body.is_truncated:
            break
        marker = resp.body.next_marker

    if not frames:
        raise RuntimeError(f"OBS 路径下未找到 CSV 文件: {obs_path}")

    df = pd.concat(frames, ignore_index=True)
    columns = [str(c) for c in df.columns.tolist()]
    rows = df.where(pd.notnull(df), None).values.tolist()
    logger.info(f"Read {len(rows)} rows from OBS path {obs_path}")
    return rows, columns
