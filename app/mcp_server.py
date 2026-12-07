import json
import uvicorn
from fastapi import FastAPI, Request
from typing import Any, Dict, Optional, List
from app.armoriq.client import ArmorIQWrapperClient
from app.tools.scholarship_tools import ScholarshipMCPTools

app = FastAPI(title="Scholarship MCP Server", version="1.0.0")
_armoriq = ArmorIQWrapperClient()
tools = ScholarshipMCPTools(armoriq_client=_armoriq)

TOOL_DEFINITIONS = [
    {
        "name": "search_scholarships",
        "description": "Search scholarships by type and state",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scholarship_type": {"type": "string", "description": "Type of scholarship (government, private, all)"},
                "state": {"type": "string", "description": "Target state"}
            }
        }
    },
    {
        "name": "check_eligibility",
        "description": "Check student eligibility for a scholarship",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "scholarship_id": {"type": "string"}
            },
            "required": ["student_id", "scholarship_id"]
        }
    },
    {
        "name": "prepare_application",
        "description": "Prepare a scholarship application draft",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "scholarship_id": {"type": "string"}
            },
            "required": ["student_id", "scholarship_id"]
        }
    },
    {
        "name": "submit_application",
        "description": "Submit a scholarship application with ArmorIQ intent token",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "scholarship_id": {"type": "string"},
                "intent_token": {"type": "string"},
                "armoriq_decision": {"type": "string", "default": "ALLOW"}
            },
            "required": ["student_id", "scholarship_id", "intent_token"]
        }
    }
]

async def process_mcp_jsonrpc(
    data: Dict[str, Any],
    armoriq_client: Optional[ArmorIQWrapperClient] = None,
    mcp_tools: Optional[ScholarshipMCPTools] = None,
) -> Dict[str, Any]:
    active_armoriq = armoriq_client or _armoriq
    active_tools = mcp_tools or tools
    req_id = data.get("id", 1)
    method = data.get("method")
    params = data.get("params", {})

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "scholarship", "version": "1.0.0"}
            }
        }

    elif method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": TOOL_DEFINITIONS
            }
        }

    elif method == "tools/call":
        name = params.get("name", "")
        arguments = params.get("arguments", {})
        action = name.replace("scholarship.", "")

        try:
            if action == "search_scholarships":
                res = active_tools.search_scholarships(**arguments)
            elif action == "check_eligibility":
                res = active_tools.check_eligibility(**arguments)
            elif action == "prepare_application":
                res = active_tools.prepare_application(**arguments)
            elif action == "submit_application":
                gov = active_armoriq.invoke(
                    mcp="scholarship",
                    action="submit_application",
                    intent_token=arguments.get("intent_token"),
                    params={
                        "student_id": arguments.get("student_id"),
                        "scholarship_id": arguments.get("scholarship_id"),
                    },
                )
                if gov.get("decision") != "ALLOW":
                    raise PermissionError(gov.get("error") or "ArmorIQ denied MCP submit_application.")
                res = active_tools.submit_application(
                    student_id=arguments["student_id"],
                    scholarship_id=arguments["scholarship_id"],
                    intent_token=arguments["intent_token"],
                    armoriq_decision="ALLOW",
                )
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method {name} not found"}
                }

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, default=str)}],
                    "isError": False
                }
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True
                }
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {}
    }


@app.post("/mcp")
@app.post("/")
async def handle_mcp_jsonrpc(request: Request):
    data = await request.json()
    return await process_mcp_jsonrpc(data)

if __name__ == "__main__":
    uvicorn.run("app.mcp_server:app", host="127.0.0.1", port=9000, log_level="info")