"""Shared ORM column types."""

from sqlalchemy import BigInteger, Integer

# MySQL 8.0 使用 BIGINT 主键；SQLite 变体为 INTEGER，使 PRIMARY KEY 成为 rowid 别名并自增。
Id = BigInteger().with_variant(Integer, "sqlite")
