#!/usr/bin/env python3
"""
Quick validation script for skills - minimal version
"""

import sys
import os
import re
import yaml
from pathlib import Path

def validate_skill(skill_path):
    """Basic validation of a skill"""
    skill_path = Path(skill_path)

    # Check SKILL.md exists
    skill_md = skill_path / 'SKILL.md'
    if not skill_md.exists():
        return False, "SKILL.md not found"

    # Read and validate frontmatter
    content = skill_md.read_text()
    if not content.startswith('---'):
        return False, "No YAML frontmatter found"

    # Extract frontmatter
    match = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
    if not match:
        return False, "Invalid frontmatter format"

    frontmatter_text = match.group(1)

    # Parse YAML frontmatter
    try:
        frontmatter = yaml.safe_load(frontmatter_text)
        if not isinstance(frontmatter, dict):
            return False, "Frontmatter must be a YAML dictionary"
    except yaml.YAMLError as e:
        return False, f"Invalid YAML in frontmatter: {e}"

    # Define allowed properties
    # + SynergyAI's dependencies: (Python libraries), requires-skills: (the other skills this one needs, [] = none)
    # context-references: (the skill's own files loaded with it, comma-separated paths inside the skill folder)
    # fetches_urls: (true/false, whether the skill fetches web pages), execution: (how the skill runs, e.g.
    # compiled-pyodide) and inject-default-provider: (true/false)
    ALLOWED_PROPERTIES = {'name', 'description', 'license', 'allowed-tools', 'metadata', 'compatibility', 'dependencies', 'requires-skills', 'context-references', 'fetches_urls', 'execution', 'inject-default-provider'}

    for flag in ('fetches_urls', 'inject-default-provider'):
        if flag in frontmatter and not isinstance(frontmatter[flag], bool):
            return False, f"{flag} must be true or false, got {frontmatter[flag]!r}"
    if 'execution' in frontmatter and not (isinstance(frontmatter['execution'], str) and frontmatter['execution'].strip()):
        return False, f"execution must be a non-empty string, got {frontmatter['execution']!r}"

    # Check for unexpected properties (excluding nested keys under metadata)
    unexpected_keys = set(frontmatter.keys()) - ALLOWED_PROPERTIES
    if unexpected_keys:
        return False, (
            f"Unexpected key(s) in SKILL.md frontmatter: {', '.join(sorted(unexpected_keys))}. "
            f"Allowed properties are: {', '.join(sorted(ALLOWED_PROPERTIES))}"
        )

    # Check required fields
    if 'name' not in frontmatter:
        return False, "Missing 'name' in frontmatter"
    if 'description' not in frontmatter:
        return False, "Missing 'description' in frontmatter"

    # Extract name for validation
    name = frontmatter.get('name', '')
    if not isinstance(name, str):
        return False, f"Name must be a string, got {type(name).__name__}"
    name = name.strip()
    if name:
        # Check naming convention (kebab-case: lowercase with hyphens)
        if not re.match(r'^[a-z0-9-]+$', name):
            return False, f"Name '{name}' should be kebab-case (lowercase letters, digits, and hyphens only)"
        if name.startswith('-') or name.endswith('-') or '--' in name:
            return False, f"Name '{name}' cannot start/end with hyphen or contain consecutive hyphens"
        # Check name length (max 64 characters per spec)
        if len(name) > 64:
            return False, f"Name is too long ({len(name)} characters). Maximum is 64 characters."

    # Extract and validate description
    description = frontmatter.get('description', '')
    if not isinstance(description, str):
        return False, f"Description must be a string, got {type(description).__name__}"
    description = description.strip()
    if description:
        # Check for angle brackets
        if '<' in description or '>' in description:
            return False, "Description cannot contain angle brackets (< or >)"
        # Check description length (max 1024 characters per spec)
        if len(description) > 1024:
            return False, f"Description is too long ({len(description)} characters). Maximum is 1024 characters."

    # Validate compatibility field if present (optional)
    compatibility = frontmatter.get('compatibility', '')
    if compatibility:
        if not isinstance(compatibility, str):
            return False, f"Compatibility must be a string, got {type(compatibility).__name__}"
        if len(compatibility) > 500:
            return False, f"Compatibility is too long ({len(compatibility)} characters). Maximum is 500 characters."

    # Validate context-references if present (optional): each path is a file inside the skill folder
    references = frontmatter.get('context-references')
    if references is not None:
        if not isinstance(references, str):
            return False, f"context-references must be a comma-separated string, got {type(references).__name__}"
        root = skill_path.resolve()
        for ref in (r.strip() for r in references.split(',')):
            if not ref:
                return False, "context-references has an empty entry"
            target = (skill_path / ref).resolve()
            if root not in target.parents:
                return False, f"context-references entry '{ref}' is outside the skill folder"
            if not target.is_file() and not _generated(target):
                return False, f"context-references entry '{ref}' does not exist"

    return True, "Skill is valid!"


def _generated(path):
    """A file the app writes at run time (e.g. a catalog refreshed at startup) is git-ignored, so it may be missing
    from a checkout. Outside a git checkout, or without git, a missing file is not held against the skill."""
    import subprocess
    where = path.parent
    while not where.exists():
        where = where.parent
    try:
        inside = subprocess.run(['git', '-C', str(where), 'rev-parse', '--is-inside-work-tree'],
                                capture_output=True, text=True)
        if inside.returncode != 0:
            return True
        ignored = subprocess.run(['git', '-C', str(where), 'check-ignore', '-q', str(path)], capture_output=True)
        return ignored.returncode == 0
    except OSError:
        return True

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python quick_validate.py <skill_directory>")
        sys.exit(1)
    
    valid, message = validate_skill(sys.argv[1])
    print(message)
    sys.exit(0 if valid else 1)