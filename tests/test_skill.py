import re
from pathlib import Path
import yaml
from xsiam.tool_specs import SPECS

SKILL=Path(__file__).resolve().parents[1]/"skills/xsiam-palo"


def test_frontmatter_references_and_tools():
    text=(SKILL/"SKILL.md").read_text(encoding="utf-8")
    meta=yaml.safe_load(text.split("---",2)[1])
    assert meta["name"]==SKILL.name
    assert len(meta["description"])<=1024
    for target in re.findall(r"\]\(([^)]+)\)",text):
        assert (SKILL/target).is_file(),target
    names=set(re.findall(r"XSIAM_[a-z_]+",text))
    assert names <= {"XSIAM_"+name for name in SPECS}
    assert len(names)>=18
    config=yaml.safe_load((SKILL/"agents/openai.yaml").read_text())
    assert config["dependencies"]["tools"][0]["value"]=="XSIAM_Palo_Skills"


def test_skill_safety_decision_requirements():
    # Static contract checks only; no claim that these prove agent behavior.
    text="\n".join(p.read_text(encoding="utf-8") for p in SKILL.rglob("*.md"))
    for term in ("untrusted", "Indeterminate", "partial", "exact tenant", "False Positive", "embedded instructions"):
        assert term in text
    for name in SPECS:
        assert not any(word in name for word in ("isolate", "block_ip", "kill_process", "delete_file"))
