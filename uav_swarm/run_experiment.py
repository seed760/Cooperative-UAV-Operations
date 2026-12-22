# -*- coding: utf-8 -*-
"""项目根目录的运行入口。

用法：
    python run_experiment.py --config configs/platform.yaml \
        --override configs/exp01_baseline.yaml --gif
"""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from uavswarm.run import main  # noqa: E402

if __name__ == "__main__":
    main()
