CREATE TABLE rule_source_scopes (
    source_id TEXT NOT NULL, version TEXT NOT NULL, source_config TEXT NOT NULL,
    PRIMARY KEY(source_id,version),
    FOREIGN KEY(source_id,version) REFERENCES rules(source_id,version)
);
INSERT INTO rule_source_scopes(source_id,version,source_config)
SELECT r.source_id,r.version,s.config FROM rules r JOIN sources s ON s.id=r.source_id;
