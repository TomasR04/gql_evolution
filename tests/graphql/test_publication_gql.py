import uuid

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.DBDefinitions import BaseDBModel, PublicationModel
from src.GraphTypeDefinitions.GraphQLContext import GraphQLContext
from src.GraphTypeDefinitions.Publication.PublicationGQLModel import (
    PUBLICATION_RBACOBJECT_ID,
)


PUBLICATION_INSERT = """
mutation($publication: PublicationInsertGQLModel!) {
  publicationInsert(publication: $publication) {
    __typename
    ... on PublicationGQLModel { id title rbacobjectId }
    ... on PublicationGQLModelInsertError { msg code location }
  }
}
"""

PUBLICATION_DELETE = """
mutation($publication: PublicationDeleteGQLModel!) {
  publicationDelete(publication: $publication) {
    __typename
    ... on PublicationGQLModelDeleteError { msg code location }
  }
}
"""


@pytest_asyncio.fixture
async def sessions():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(BaseDBModel.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_publication_insert_uses_shared_rbac_object(
    sessions,
    ExplicitSchema,
    WhoAmIExtensionOverride,
    RolePermissionSchemaExtensionOverride,
):
    user_id = str(uuid.uuid4())
    role = {"roletype": {"name": "administrátor"}}
    WhoAmIExtensionOverride.set_user({"id": user_id, "roles": [role]})
    RolePermissionSchemaExtensionOverride.set_response({"result": [role]})

    result = await ExplicitSchema.execute(
        PUBLICATION_INSERT,
        variable_values={"publication": {"title": "Nová publikace"}},
        context_value=GraphQLContext(
            request=None,
            session_maker_factory=lambda: sessions,
        ),
    )

    assert result.errors is None
    inserted = result.data["publicationInsert"]
    assert inserted["__typename"] == "PublicationGQLModel"
    assert inserted["rbacobjectId"] == str(PUBLICATION_RBACOBJECT_ID)

    async with sessions() as session:
        row = await session.get(PublicationModel, uuid.UUID(inserted["id"]))
    assert row.rbacobject_id == PUBLICATION_RBACOBJECT_ID


async def test_publication_delete_rejects_stale_lastchange(
    sessions,
    ExplicitSchema,
    WhoAmIExtensionOverride,
    RolePermissionSchemaExtensionOverride,
):
    user_id = str(uuid.uuid4())
    role = {"roletype": {"name": "administrátor"}}
    WhoAmIExtensionOverride.set_user({"id": user_id, "roles": [role]})
    RolePermissionSchemaExtensionOverride.set_response({"result": [role]})

    inserted_result = await ExplicitSchema.execute(
        PUBLICATION_INSERT,
        variable_values={"publication": {"title": "Keep this publication"}},
        context_value=GraphQLContext(
            request=None,
            session_maker_factory=lambda: sessions,
        ),
    )
    publication_id = inserted_result.data["publicationInsert"]["id"]

    deleted_result = await ExplicitSchema.execute(
        PUBLICATION_DELETE,
        variable_values={
            "publication": {
                "id": publication_id,
                "lastchange": "2000-01-01T00:00:00",
            }
        },
        context_value=GraphQLContext(
            request=None,
            session_maker_factory=lambda: sessions,
        ),
    )

    assert deleted_result.errors is None
    result = deleted_result.data["publicationDelete"]
    assert result["__typename"] == "PublicationGQLModelDeleteError"
    assert "outdated" in result["msg"]

    async with sessions() as session:
        row = await session.get(PublicationModel, uuid.UUID(publication_id))
    assert row is not None
