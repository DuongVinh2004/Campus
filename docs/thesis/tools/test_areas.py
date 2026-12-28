# Counts test_*.py files and test functions per area for the table in 6.2.1. Run from docs/thesis: python -X utf8 tools/test_areas.py <commit>
import collections, io, re, subprocess, sys, tarfile
AREAS = {
    "assistant": "rag_v2 evals agents unified_final unified_completion unified_workflow13a input_media unit/retrieval unit/agent unit/agents unit/conversation unit/ai unit/llm unit/assistance"
                 " unit/runtime_review test_safety_rules.py test_intent_routing.py test_agent_graph.py",
    "knowledge": "knowledge_platform unit/ingestion unit/knowledge unit/scanning worker",
    "learning": "learning_entry learning_review unit/learning unit/learning_tutor unit/learning_pptx",
    "training": "training records accounts",
    "services": "campus_ops announcements policy_rules policy_impact procedures proactive unified_personal13b unit/policy unit/policy_graph unit/document_request unit/ticket unit/schedule unit/handover unit/action unit/actions",
    "contract": "api contract contracts security architecture unit/identity unit/authorization unit/test_access_matrix.py",
}
raw = subprocess.run(["git", "archive", "--format=tar", sys.argv[1], "tests"], cwd="../..", capture_output=True, check=True).stdout
tar = tarfile.open(fileobj=io.BytesIO(raw))
files, functions = collections.Counter(), collections.Counter()
for member in tar.getmembers():
    path = member.name.split("/")
    if not (member.isfile() and re.fullmatch(r"test_.*\.py", path[-1])):
        continue
    keys = {path[1], "/".join(path[1:3])}
    area = [name for name, folders in AREAS.items() if keys & set(folders.split())] or ["rest"]
    if len(area) != 1:
        sys.exit(f"{member.name}: {area}")
    files[area[0]] += 1
    functions[area[0]] += len(re.findall(rb"^\s*(?:async )?def test_", tar.extractfile(member).read(), re.M))
for area in [*AREAS, "rest"]:
    print(area, files[area], functions[area])
print("total", sum(files.values()), sum(functions.values()))
