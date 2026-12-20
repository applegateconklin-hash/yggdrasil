"""Independent resident computing prototype."""

from .adapter import ExecutionAdapterV1, Identity, AdapterError
from .runtime import Limits, WasiRuntime, SandboxUnavailable

__all__ = ["ExecutionAdapterV1", "Identity", "AdapterError", "Limits", "WasiRuntime", "SandboxUnavailable"]

from .bridge import ResidentComputeBridgeV1, Principal
__all__ += ["ResidentComputeBridgeV1", "Principal"]

from .admission import HostAdmission
__all__ += ["HostAdmission"]

from .player import OwnerGameBridgeV1, MockPlayerAuthorization, MockGameSharing
from .project_state import ProjectStateV1
__all__ += ["OwnerGameBridgeV1", "MockPlayerAuthorization", "ProjectStateV1"]
