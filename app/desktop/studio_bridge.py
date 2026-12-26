"""Read-only view of the existing LangGraph topology; no model execution."""
from app.desktop.gateway_protocol import run_static_gateway
MARKER = "GM_STUDIO_TOPOLOGY_JSON:"


def describe_graph(graph):
    """Convert a LangGraph drawing object to a stable JSON-friendly shape."""
    nodes = getattr(graph, "nodes", {})
    edges = getattr(graph, "edges", [])
    node_ids = [str(k) for k in (nodes.keys() if hasattr(nodes, "keys") else [])]
    connections = [
        {"source": str(e.source), "target": str(e.target)} for e in edges
    ]
    return {"nodes": node_ids, "edges": connections, "mode": "topology_only"}


def read_topology():
    from app.agent.graph_workflow import build_workflow
    return describe_graph(build_workflow().get_graph())


def main() -> None:
    raise SystemExit(run_static_gateway(read_topology, MARKER, error_limit=400, json_default=None))


if __name__ == "__main__":
    main()