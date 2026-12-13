"""Reserved D02/D03 integration seams. No implementation or dispatcher is registered."""
from typing import Protocol
from uuid import UUID

class ScopeReviewer(Protocol):
    def review(self, project: UUID, source_grid: UUID, immutable_revision: int) -> UUID: ...

class ReviewedJobQueue(Protocol):
    def enqueue(self, project: UUID, server_review: UUID, immutable_revision: int) -> UUID: ...

def capabilities():
    return {"release":"D01","sample_result":"authored-simulation","scope_reviewer":None,
            "edit_queue":None,"actual_adoption":False,"external_transfer":False}
