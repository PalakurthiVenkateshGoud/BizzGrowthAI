from sqlalchemy import event
from sqlalchemy.orm import Session, with_loader_criteria

from app.database.connection import Base
from app.models.entities import OwnedRecord

AUTHENTICATED_USER_ID_KEY = "authenticated_user_id"
_OWNED_MODELS = tuple(
    mapper.class_
    for mapper in Base.registry.mappers
    if issubclass(mapper.class_, OwnedRecord)
)


def set_authenticated_user_id(db: Session, user_id: int) -> None:
    db.info[AUTHENTICATED_USER_ID_KEY] = user_id


@event.listens_for(Session, "do_orm_execute")
def _scope_owned_queries(execute_state) -> None:
    user_id = execute_state.session.info.get(AUTHENTICATED_USER_ID_KEY)
    if not isinstance(user_id, int):
        return

    if execute_state.is_select:
        execute_state.statement = execute_state.statement.options(
            *(
                with_loader_criteria(
                    model,
                    model.owner_id == user_id,
                    include_aliases=True,
                )
                for model in _OWNED_MODELS
            )
        )
        return

    if execute_state.is_update or execute_state.is_delete:
        mapper = execute_state.bind_mapper
        if mapper is not None and issubclass(mapper.class_, OwnedRecord):
            execute_state.statement = execute_state.statement.where(
                mapper.class_.owner_id == user_id
            )


@event.listens_for(Session, "before_flush")
def _assign_record_owner(
    db: Session,
    _flush_context,
    _instances,
) -> None:
    user_id = db.info.get(AUTHENTICATED_USER_ID_KEY)
    if not isinstance(user_id, int):
        return

    for record in db.new:
        if isinstance(record, OwnedRecord):
            if record.owner_id not in (None, user_id):
                raise ValueError("A record cannot be assigned to another user.")
            record.owner_id = user_id

    for record in db.dirty:
        if isinstance(record, OwnedRecord) and record.owner_id != user_id:
            raise ValueError("A record owner cannot be changed.")
