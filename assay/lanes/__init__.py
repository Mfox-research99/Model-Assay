from .base import Lane, Trial
from .lane_python import PythonLane
from .lane_agentic import AgenticLane
from .lane_factual import FactualLane
from .lane_vision import VisionLane
from .lane_frontend import FrontendLane
from .lane_writing import WritingLane

LANES = {
    lane.name: lane
    for lane in (PythonLane, AgenticLane, FactualLane, VisionLane, FrontendLane, WritingLane)
}

# Cheap, mechanically graded lanes run first so weak candidates are eliminated
# before the expensive agentic lane and before anyone spends attention judging.
SCREEN_ORDER = ["python", "factual", "vision", "agentic", "frontend", "writing"]

__all__ = ["Lane", "Trial", "LANES", "SCREEN_ORDER"]
