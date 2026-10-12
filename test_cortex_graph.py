import sys
import os
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, r"d:\Friday_v1")

from core.memory.memory_manager import memory_engine

def run_tests():
    print("=== TEST 1: CORE SEED ENTITIES AND RELATIONS ===")
    rishi = memory_engine.get_entity("Rishi")
    assert rishi is not None, "Rishi entity should be seeded"
    print(f"Found Rishi: {rishi['name']} ({rishi['entity_type']}), Aliases: {rishi['aliases']}")

    friday = memory_engine.get_entity("FRIDAY")
    assert friday is not None, "FRIDAY entity should be seeded"
    print(f"Found FRIDAY: {friday['name']} ({friday['entity_type']})")

    related_to_rishi = memory_engine.query_related("Rishi", max_depth=1)
    print(f"Direct relations for Rishi: {len(related_to_rishi)}")
    for r in related_to_rishi:
        print(f"  • Rishi ──[{r['rel_type']}]──► {r['name']} ({r['entity_type']})")
    assert len(related_to_rishi) >= 4, "Rishi should have direct relations to FRIDAY, Redmi, PC, and Project FRIDAY"
    print("PASS 1\n")

    print("=== TEST 2: ENTITY UPSERT AND ALIAS RESOLUTION ===")
    # Add Peter Parker with alias 'Spidy' and phone attribute
    p_id = memory_engine.upsert_entity(
        name="Peter Parker",
        entity_type="person",
        aliases=["Spidy", "Spider-Man", "Pete"],
        attributes={"phone": "9876543210", "role": "Intern"}
    )
    print(f"Upserted Peter Parker: {p_id}")

    # Resolve via alias "Spidy"
    resolved = memory_engine.resolve_entity("Spidy")
    assert resolved is not None, "Should resolve Peter via alias 'Spidy'"
    assert resolved["name"] == "Peter Parker", f"Expected Peter Parker, got {resolved['name']}"
    print(f"Resolved 'Spidy' -> {resolved['name']} (Aliases: {resolved['aliases']})")

    # Resolve phone number via alias
    phone = memory_engine.resolve_contact_phone("Spidy")
    assert phone == "9876543210", f"Expected 9876543210, got {phone}"
    print(f"Resolved contact phone for 'Spidy': {phone}")
    print("PASS 2\n")

    print("=== TEST 3: MULTI-HOP GRAPH RECURSIVE QUERY ===")
    # Build a 3-hop chain: Rishi -> FRIEND_OF -> Ayush -> WORKS_ON -> Project Quantum -> USES -> Rust
    memory_engine.upsert_entity("Ayush", "person", aliases=["bro"], attributes={"phone": "9998887776"})
    memory_engine.upsert_entity("Project Quantum", "project", attributes={"domain": "Quantum Computing"})
    memory_engine.upsert_entity("Rust", "technology", attributes={"version": "1.80"})

    memory_engine.link_entities("Rishi", "FRIEND_OF", "Ayush", context="College classmate")
    memory_engine.link_entities("Ayush", "WORKS_ON", "Project Quantum", context="Lead architect")
    memory_engine.link_entities("Project Quantum", "USES_LANGUAGE", "Rust", context="Systems layer")

    # Query 2 hops from Rishi
    two_hop = memory_engine.query_related("Rishi", max_depth=2)
    names_2hop = [item["name"] for item in two_hop]
    print(f"2-Hop neighbors of Rishi: {names_2hop}")
    assert "Ayush" in names_2hop
    assert "Project Quantum" in names_2hop

    # Query 3 hops from Rishi
    three_hop = memory_engine.query_related("Rishi", max_depth=3)
    names_3hop = [item["name"] for item in three_hop]
    print(f"3-Hop neighbors of Rishi: {names_3hop}")
    assert "Rust" in names_3hop, "Rust should be found 3 hops away from Rishi"
    print("PASS 3\n")

    print("=== TEST 4: SHORTEST PATH TRAVERSAL ===")
    path = memory_engine.find_path("Rishi", "Rust", max_depth=4)
    path_names = [e["name"] for e in path]
    path_str = " -> ".join(path_names)
    print(f"Shortest path from Rishi to Rust: {path_str}")
    assert path_names == ["Rishi", "Ayush", "Project Quantum", "Rust"], f"Unexpected path: {path_names}"
    print("PASS 4\n")

    print("=== TEST 5: DYNAMIC PROMPT CONTEXT INJECTION ===")
    prompt_context = memory_engine.get_dynamic_context_summary()
    print("Prompt Context Summary:\n" + prompt_context)
    assert "Cortex Knowledge Graph" in prompt_context, "Prompt context should include Cortex Graph section"
    assert "Xiaomi Redmi Note 11" in prompt_context
    print("PASS 5\n")

    print("=== TEST 6: GRAPH VISUALIZATION EXPORT FOR HUD ===")
    vis_data = memory_engine.get_graph_visualization_data()
    print(f"Total Nodes: {len(vis_data['nodes'])}, Total Links: {len(vis_data['links'])}")
    assert len(vis_data["nodes"]) >= 7
    assert len(vis_data["links"]) >= 7
    print("Sample Node:", vis_data["nodes"][0])
    print("Sample Link:", vis_data["links"][0])
    print("PASS 6\n")

    print("=== TEST 7: LATENCY BENCHMARK (1,000 MULTI-HOP TRAVERSALS) ===")
    t0 = time.perf_counter()
    iterations = 1000
    for _ in range(iterations):
        memory_engine.query_related("Rishi", max_depth=2)
    elapsed_total_ms = (time.perf_counter() - t0) * 1000
    avg_latency_ms = elapsed_total_ms / iterations
    print(f"1,000 queries completed in {elapsed_total_ms:.2f}ms")
    print(f"Average Query Latency: {avg_latency_ms:.4f} ms per 2-hop traversal!")
    assert avg_latency_ms < 1.0, f"Query latency should be sub-millisecond, got {avg_latency_ms:.4f}ms"
    print("PASS 7\n")

    print("ALL STARK CORTEX GRAPH TESTS AND BENCHMARKS PASSED PERFECTLY!")

if __name__ == "__main__":
    run_tests()
