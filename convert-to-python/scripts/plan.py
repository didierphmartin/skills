"""plan.py — check the model and prepare the output repository (see core_plan)."""
import sys

import core_plan
import target_lang

if __name__ == "__main__":
    sys.exit(core_plan.main(target_lang))
