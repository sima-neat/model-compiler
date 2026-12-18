import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"


def description(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("description: "):
            return line[len("description: "):]
    raise AssertionError(f"no description line in {path}")


class SkillDescriptionTests(unittest.TestCase):
    def test_playbook_repeats_the_skill_description(self):
        for skill in sorted(p.parent for p in SKILLS.glob("*/SKILL.md")):
            with self.subTest(skill=skill.name):
                self.assertEqual(description(skill / "playbook.yml"), description(skill / "SKILL.md"))

    def test_descriptions_fit_the_skill_listing(self):
        # Claude Code lists a skill by name alone when the descriptions of every installed skill do
        # not fit its listing budget (#196); keep each near the 200 characters that fit.
        for skill in sorted(p.parent for p in SKILLS.glob("*/SKILL.md")):
            with self.subTest(skill=skill.name):
                self.assertLessEqual(len(description(skill / "SKILL.md")), 250)

    def test_descriptions_are_valid_unquoted_yaml(self):
        # The descriptions are unquoted YAML values, which ": " ends.
        for skill in sorted(p.parent for p in SKILLS.glob("*/SKILL.md")):
            with self.subTest(skill=skill.name):
                self.assertNotIn(": ", description(skill / "SKILL.md"))

    def test_surgery_is_used_for_freezing_dynamic_input_shapes(self):
        use_when = description(SKILLS / "model_surgery/SKILL.md").split("Use when ", 1)[1].split(". ", 1)[0]
        self.assertIn("dynamic or symbolic ONNX input shapes converted to fixed shapes", use_when)


if __name__ == "__main__":
    unittest.main()
