from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings


# Strictly read-only FreeCAD MCP tools permitted by M17 security policy.
# Unrestricted execution tools (e.g. execute_code, run_macro, edit_object) are explicitly blocked.
_ALLOWED_READONLY_TOOLS = frozenset(
    {
        "list_documents",
        "get_documents",
        "get_document",
        "get_objects",
        "get_object",
        "get_parts_list",
        "get_bounding_box",
        "get_geometry",
        "get_sheet_metal_features",
        "measure_distance",
    }
)
_BLOCKED_UNSAFE_TOOLS = frozenset(
    {
        "execute_code",
        "run_code",
        "run_macro",
        "create_object",
        "edit_object",
        "delete_object",
        "save_document",
    }
)


@dataclass
class MCPToolSpec:
    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)


@dataclass
class FreeCADFeatureGeometry:
    object_name: str
    feature_type: str
    bbox_mm: dict[str, float] = field(default_factory=dict)
    dimensions_mm: dict[str, float] = field(default_factory=dict)
    properties: dict[str, Any] = field(default_factory=dict)
    source_reference: str = ""


@dataclass
class FreeCADInspectionResult:
    connected: bool = False
    server_url: str = ""
    document_name: str | None = None
    document_path: str | None = None
    available_tools: list[MCPToolSpec] = field(default_factory=list)
    features: list[FreeCADFeatureGeometry] = field(default_factory=list)
    thickness_mm: float | None = None
    material_name: str | None = None
    units: str = "mm"
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


class FreeCADMCPClient:
    """
    Optional, read-only MCP client adapter for neka-nat/freecad-mcp.
    Connects over JSON-RPC/HTTP when configured and reachable; never assumes connection
    from configuration alone and never executes unrestricted remote code.
    """

    def __init__(
        self,
        server_url: str | None = None,
        timeout_sec: float | None = None,
        allowed_workspaces: list[Path] | None = None,
    ) -> None:
        settings = get_settings()
        self.server_url = (server_url if server_url is not None else settings.freecad_mcp_url).strip()
        self.timeout_sec = float(
            timeout_sec if timeout_sec is not None else settings.freecad_mcp_timeout_sec
        )
        if allowed_workspaces is not None:
            self.allowed_workspaces = [p.resolve() for p in allowed_workspaces]
        elif settings.freecad_allowed_workspaces.strip():
            self.allowed_workspaces = [
                Path(p.strip()).resolve()
                for p in settings.freecad_allowed_workspaces.split(";")
                if p.strip()
            ]
        else:
            self.allowed_workspaces = [settings.upload_path.resolve()]

    def is_path_authorized(self, candidate_path: str | Path) -> bool:
        """Verify document path resolves inside an authorized workspace."""
        try:
            resolved = Path(candidate_path).resolve()
        except Exception:
            return False
        return any(
            resolved == ws or ws in resolved.parents
            for ws in self.allowed_workspaces
        )

    def _rpc_call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.server_url:
            raise ConnectionError("FreeCAD MCP URL is not configured.")

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params or {},
        }
        with httpx.Client(timeout=self.timeout_sec) as client:
            resp = client.post(
                self.server_url,
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            resp.raise_for_status()
            data = resp.json()

        if not isinstance(data, dict):
            raise ValueError("Invalid JSON-RPC response from FreeCAD MCP server.")
        if "error" in data and data["error"]:
            err = data["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            raise RuntimeError(f"MCP RPC error: {msg}")
        return data.get("result") or {}

    def list_tools(self) -> list[MCPToolSpec]:
        """Dynamically inspect available MCP tools and schemas."""
        result = self._rpc_call("tools/list", {})
        raw_tools = result.get("tools", []) if isinstance(result, dict) else []
        specs: list[MCPToolSpec] = []
        for item in raw_tools:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            specs.append(
                MCPToolSpec(
                    name=str(item["name"]),
                    description=str(item.get("description", "")),
                    input_schema=dict(item.get("inputSchema") or item.get("input_schema") or {}),
                )
            )
        return specs

    def call_readonly_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Invoke an allowed read-only MCP tool; block code execution and mutating tools."""
        if tool_name in _BLOCKED_UNSAFE_TOOLS or tool_name not in _ALLOWED_READONLY_TOOLS:
            raise PermissionError(
                f"Security policy blocked MCP tool '{tool_name}'. Only read-only inspection tools are permitted."
            )
        args = dict(arguments or {})
        doc_path = args.get("path") or args.get("document_path") or args.get("file_path")
        if doc_path and not self.is_path_authorized(doc_path):
            raise PermissionError(
                f"Document path '{doc_path}' is outside authorized workspaces."
            )
        return self._rpc_call("tools/call", {"name": tool_name, "arguments": args})

    def inspect_document(
        self,
        document_name: str | None = None,
        document_path: str | Path | None = None,
    ) -> FreeCADInspectionResult:
        """
        Attempt to connect to FreeCAD MCP, discover tools, and extract read-only CAD geometry.
        Never raises on connection/timeout/unavailable errors; returns connected=False instead.
        """
        if not self.server_url:
            return FreeCADInspectionResult(
                connected=False,
                server_url="",
                error="FreeCAD MCP server URL not configured; using OCR/OpenCV/Shapely pipeline.",
            )

        if document_path is not None and not self.is_path_authorized(document_path):
            return FreeCADInspectionResult(
                connected=False,
                server_url=self.server_url,
                document_path=str(document_path),
                error=f"Security policy rejected unauthorized document path: {document_path}",
            )

        try:
            tools = self.list_tools()
        except httpx.TimeoutException as exc:
            return FreeCADInspectionResult(
                connected=False,
                server_url=self.server_url,
                error=f"FreeCAD MCP connection timed out after {self.timeout_sec}s: {exc}",
            )
        except Exception as exc:
            return FreeCADInspectionResult(
                connected=False,
                server_url=self.server_url,
                error=f"FreeCAD MCP unavailable: {exc}",
            )

        tool_names = {t.name for t in tools}
        warnings: list[str] = []
        target_doc = document_name

        # Discover active document if none explicitly requested
        if not target_doc and ("list_documents" in tool_names or "get_documents" in tool_names):
            list_tool = "list_documents" if "list_documents" in tool_names else "get_documents"
            try:
                doc_res = self.call_readonly_tool(list_tool, {})
                docs = self._extract_payload_list(doc_res)
                if docs:
                    first = docs[0]
                    target_doc = first.get("name") if isinstance(first, dict) else str(first)
            except Exception as exc:
                warnings.append(f"Failed to list FreeCAD documents: {exc}")

        if not target_doc:
            return FreeCADInspectionResult(
                connected=True,
                server_url=self.server_url,
                available_tools=tools,
                warnings=warnings + ["No open FreeCAD document found for inspection."],
            )

        # Fetch objects/features using read-only tools
        raw_objects: list[dict[str, Any]] = []
        obj_tool = next(
            (name for name in ("get_objects", "get_parts_list", "get_geometry") if name in tool_names),
            None,
        )
        if obj_tool:
            try:
                obj_res = self.call_readonly_tool(obj_tool, {"doc_name": target_doc})
                for item in self._extract_payload_list(obj_res):
                    if isinstance(item, dict):
                        raw_objects.append(item)
            except Exception as exc:
                warnings.append(f"Failed to inspect objects via {obj_tool}: {exc}")

        features, thickness_mm, material_name = self._parse_freecad_objects(
            target_doc, obj_tool or "mcp", raw_objects
        )
        return FreeCADInspectionResult(
            connected=True,
            server_url=self.server_url,
            document_name=target_doc,
            document_path=str(document_path) if document_path else None,
            available_tools=tools,
            features=features,
            thickness_mm=thickness_mm,
            material_name=material_name,
            units="mm",
            warnings=warnings,
        )

    @staticmethod
    def _extract_payload_list(result: dict[str, Any]) -> list[Any]:
        if "items" in result and isinstance(result["items"], list):
            return result["items"]
        if "objects" in result and isinstance(result["objects"], list):
            return result["objects"]
        if "documents" in result and isinstance(result["documents"], list):
            return result["documents"]
        content = result.get("content")
        if isinstance(content, list):
            parsed: list[Any] = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    try:
                        data = json.loads(block.get("text", "[]"))
                        if isinstance(data, list):
                            parsed.extend(data)
                        elif isinstance(data, dict):
                            parsed.append(data)
                    except json.JSONDecodeError:
                        continue
            return parsed
        return []

    @staticmethod
    def _parse_freecad_objects(
        doc_name: str,
        tool_name: str,
        raw_objects: list[dict[str, Any]],
    ) -> tuple[list[FreeCADFeatureGeometry], float | None, str | None]:
        features: list[FreeCADFeatureGeometry] = []
        thickness_mm: float | None = None
        material_name: str | None = None

        for obj in raw_objects:
            name = str(obj.get("Name") or obj.get("name") or "Feature")
            type_id = str(obj.get("TypeId") or obj.get("type") or "Part::Feature")
            props = dict(obj.get("Properties") or obj.get("properties") or obj)

            if thickness_mm is None:
                for key in ("Thickness", "thickness", "thickness_mm", "SheetThickness"):
                    if key in props and props[key] is not None:
                        try:
                            thickness_mm = float(props[key])
                            break
                        except (TypeError, ValueError):
                            pass

            if material_name is None:
                for key in ("Material", "material", "MaterialName"):
                    if key in props and props[key]:
                        material_name = str(props[key])
                        break

            # Map FreeCAD SheetMetal workbench / Part types to M17 sheet-metal feature types
            low_type = f"{type_id} {name}".lower()
            if "bend" in low_type:
                ftype = "bend"
            elif "hole" in low_type or "cylinder" in low_type:
                ftype = "hole"
            elif "slot" in low_type:
                ftype = "slot"
            elif "cut" in low_type or "pocket" in low_type:
                ftype = "cutout"
            elif "relief" in low_type:
                ftype = "relief"
            elif "flange" in low_type or "wall" in low_type:
                ftype = "flange"
            else:
                ftype = "part_body"

            bbox_raw = obj.get("BoundingBox") or obj.get("bbox") or {}
            bbox_mm = {
                str(k): float(v)
                for k, v in bbox_raw.items()
                if isinstance(v, (int, float))
            } if isinstance(bbox_raw, dict) else {}

            dims_mm: dict[str, float] = {}
            for k in ("Radius", "radius", "BendRadius", "Angle", "angle", "Diameter", "diameter", "Width", "width", "Length", "length", "Height", "height", "Thickness", "thickness"):
                if k in props and isinstance(props[k], (int, float)):
                    dims_mm[k.lower()] = float(props[k])

            features.append(
                FreeCADFeatureGeometry(
                    object_name=name,
                    feature_type=ftype,
                    bbox_mm=bbox_mm,
                    dimensions_mm=dims_mm,
                    properties=props,
                    source_reference=f"freecad://{doc_name}/{name} via {tool_name}",
                )
            )

        return features, thickness_mm, material_name
