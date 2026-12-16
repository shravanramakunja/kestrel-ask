import pytest

from agent.agent import validate_sql


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE transactions",
        "SELECT 1; DROP TABLE transactions",
        "SELECT 1; SELECT 2",
        "SELECT * FROM read_csv('data/accounts.csv')",
        "SHOW TABLES",
        "DELETE FROM transactions",
        "INSERT INTO accounts VALUES ('x')",
    ],
)
def test_guard_rejects_unsafe_sql(sql):
    with pytest.raises(ValueError):
        validate_sql(sql)


def test_guard_accepts_select():
    assert validate_sql("SELECT * FROM accounts;") == "SELECT * FROM accounts"


def test_guard_accepts_with():
    sql = "WITH x AS (SELECT * FROM accounts) SELECT * FROM x"
    assert validate_sql(sql) == sql
