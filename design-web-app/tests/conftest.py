from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
FIX = SKILL / "tests" / "fixtures"
JAVA_FIX = FIX / "java"
DT7 = JAVA_FIX / "daytrader7" / "model"
PBW = JAVA_FIX / "pbw" / "model"
CAFE = JAVA_FIX / "cafe" / "model"
