import fs from "node:fs";
import path from "node:path";
import { EditingSkill, parseEditingSkill } from "./skillSchema";

/** Load and validate a single compiled skill.json from disk. */
export function loadEditingSkillFile(skillJsonPath: string): EditingSkill {
  const raw = JSON.parse(fs.readFileSync(skillJsonPath, "utf-8")) as unknown;
  return parseEditingSkill(raw);
}

/** Discover and validate all compiled EditingSkill artifacts under v2/skills/. */
export function loadSkillRegistry(skillsRoot: string): Record<string, EditingSkill> {
  const registry: Record<string, EditingSkill> = {};
  if (!fs.existsSync(skillsRoot)) {
    return registry;
  }
  for (const entry of fs.readdirSync(skillsRoot, { withFileTypes: true })) {
    if (!entry.isDirectory()) {
      continue;
    }
    const candidate = path.join(skillsRoot, entry.name, "skill.json");
    if (!fs.existsSync(candidate)) {
      continue;
    }
    const parsed = loadEditingSkillFile(candidate);
    registry[parsed.skill_id] = parsed;
  }
  return registry;
}
