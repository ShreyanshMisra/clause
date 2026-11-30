-- Optional backend (VECTOR_BACKEND=snowflake). The default local backend needs none of this.
CREATE WAREHOUSE IF NOT EXISTS CLAUSE_WH WAREHOUSE_SIZE = XSMALL AUTO_SUSPEND = 60 AUTO_RESUME = TRUE;
CREATE DATABASE IF NOT EXISTS CLAUSE_DB;
CREATE SCHEMA IF NOT EXISTS CLAUSE_DB.PUBLIC;
CREATE TABLE IF NOT EXISTS CLAUSE_DB.PUBLIC.STATUTES (
  id         STRING PRIMARY KEY,
  chapter    STRING,
  section    STRING,
  title      STRING,
  text       STRING,
  citation   STRING,   -- preformatted cite for regulations / case law (e.g. 105 CMR 410.180)
  topic_tags STRING,   -- JSON array, used for the keyword-overlap boost
  source_url STRING,
  embedding  VECTOR(FLOAT, 768)
);
-- Upgrading an existing table created by an older version of this script:
ALTER TABLE CLAUSE_DB.PUBLIC.STATUTES ADD COLUMN IF NOT EXISTS citation STRING;
ALTER TABLE CLAUSE_DB.PUBLIC.STATUTES ADD COLUMN IF NOT EXISTS topic_tags STRING;
ALTER TABLE CLAUSE_DB.PUBLIC.STATUTES ADD COLUMN IF NOT EXISTS source_url STRING;
