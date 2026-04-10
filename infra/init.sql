-- Creates the test database alongside the main one.
-- Main database (stratum) is created by POSTGRES_DB env var.
CREATE DATABASE stratum_test;
GRANT ALL PRIVILEGES ON DATABASE stratum_test TO stratum;
