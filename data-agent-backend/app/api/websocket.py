"""WebSocket handler for streaming agent responses."""

import json

from fastapi import WebSocket, WebSocketDisconnect, Depends
from sqlalchemy.orm import Session
from loguru import logger

from app.db.mysql import get_db, SessionLocal, get_db_session
from app.agent.supervisor import classify_intent
from app.agent.sql_agent import generate_sql, execute_generated_sql
from app.agent.llm import call_llm_stream
from app.tools.chart_generator import generate_chart_config
from app.config import settings


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, WebSocket] = {}

    async def connect(self, session_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[session_id] = websocket

    def disconnect(self, session_id: str):
        self.active_connections.pop(session_id, None)

    async def send_json(self, session_id: str, data: dict):
        ws = self.active_connections.get(session_id)
        if ws:
            await ws.send_json(data)

    async def send_text_chunk(self, session_id: str, chunk: str):
        await self.send_json(session_id, {"type": "text_chunk", "content": chunk})


manager = ConnectionManager()


async def websocket_chat(websocket: WebSocket, session_id: str):
    """Handle WebSocket chat with streaming response."""
    await manager.connect(session_id, websocket)

    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            user_message = data.get("message", "")

            if not user_message:
                continue

            await manager.send_json(session_id, {"type": "status", "content": "正在分析您的问题..."})

            intent_result = classify_intent(user_message)
            intent = intent_result.get("intent", "sql_query")
            keywords = intent_result.get("keywords", [])
            ds_hint = intent_result.get("data_source_hint", "auto")

            if intent == "clarification":
                q = intent_result.get("clarification_question", "请进一步描述您的需求。")
                await manager.send_json(session_id, {"type": "clarification", "content": q})
                continue

            await manager.send_json(session_id, {"type": "status", "content": "正在生成SQL并查询数据..."})

            with get_db_session() as db:
                result = execute_generated_sql(db, user_message, ds_hint, keywords)

            await manager.send_json(session_id, {
                "type": "sql",
                "content": result.get("sql", ""),
                "explanation": result.get("explanation", ""),
            })

            if result["success"]:
                await manager.send_json(session_id, {
                    "type": "data",
                    "columns": result.get("columns", []),
                    "data": result.get("data", [])[:100],
                    "row_count": result.get("row_count", 0),
                })

                await manager.send_json(session_id, {"type": "status", "content": "正在生成数据分析..."})

                summary_prompt = (
                    f"用户问题: {user_message}\n"
                    f"查询结果({result['row_count']}行): "
                    f"{json.dumps(result['data'][:10], ensure_ascii=False, default=str)}\n\n"
                    f"请用简洁的中文总结查询结果。"
                )
                for chunk in call_llm_stream(summary_prompt):
                    await manager.send_text_chunk(session_id, chunk)

                if result["data"]:
                    chart_config = generate_chart_config(
                        result["columns"], result["data"],
                        user_message, result["row_count"]
                    )
                    if chart_config.get("success"):
                        await manager.send_json(session_id, {
                            "type": "chart",
                            "config": chart_config,
                        })
            else:
                await manager.send_json(session_id, {
                    "type": "error",
                    "content": result.get("error", "查询失败"),
                })

            await manager.send_json(session_id, {"type": "done"})

    except WebSocketDisconnect:
        manager.disconnect(session_id)
        logger.info(f"WebSocket disconnected: {session_id}")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        await manager.send_json(session_id, {"type": "error", "content": str(e)})
