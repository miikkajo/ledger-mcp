-- Run by deploy/deploy.sh, which fills in the generated password.
CREATE USER IF NOT EXISTS 'ledger_mcp'@'%' IDENTIFIED BY '@PASSWORD@';
ALTER USER 'ledger_mcp'@'%' IDENTIFIED BY '@PASSWORD@';
-- Drop grants left by earlier versions, so the list below is complete.
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'ledger_mcp'@'%';
GRANT SELECT ON ledger.changes TO 'ledger_mcp'@'%';
GRANT SELECT ON ledger.facts TO 'ledger_mcp'@'%';
GRANT SELECT ON ledger.hosts TO 'ledger_mcp'@'%';
GRANT SELECT ON ledger.packages TO 'ledger_mcp'@'%';
GRANT SELECT ON ledger.reports TO 'ledger_mcp'@'%';
GRANT SELECT ON ledger.servers TO 'ledger_mcp'@'%';
GRANT SELECT ON ledger.services TO 'ledger_mcp'@'%';
