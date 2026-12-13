CREATE TABLE principals(id text PRIMARY KEY);
INSERT INTO principals VALUES ('studio-a'), ('studio-b');
CREATE TABLE projects(
 id uuid PRIMARY KEY, owner text NOT NULL REFERENCES principals,
 title text NOT NULL, rev integer NOT NULL CHECK(rev>=1),
 deleted boolean NOT NULL DEFAULT false, context jsonb, draft jsonb NOT NULL DEFAULT '{}',
 source uuid, shortlist uuid, created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX project_list ON projects(owner,id) WHERE NOT deleted;
CREATE TABLE uploads(
 project uuid NOT NULL REFERENCES projects, id uuid NOT NULL, fixture text NOT NULL,
 digest text NOT NULL, mime text NOT NULL, size integer NOT NULL, expires timestamptz NOT NULL,
 received boolean NOT NULL DEFAULT false, finalized boolean NOT NULL DEFAULT false,
 PRIMARY KEY(project,id)
);
CREATE TABLE assets(
 project uuid NOT NULL REFERENCES projects, id uuid NOT NULL, fixture text NOT NULL,
 metadata jsonb NOT NULL, PRIMARY KEY(project,id)
);
ALTER TABLE projects ADD FOREIGN KEY(id,source) REFERENCES assets(project,id);
ALTER TABLE projects ADD FOREIGN KEY(id,shortlist) REFERENCES assets(project,id);
CREATE TABLE history(
 project uuid NOT NULL REFERENCES projects, rev integer NOT NULL, action text NOT NULL,
 actor text NOT NULL REFERENCES principals, snapshot jsonb NOT NULL, ts timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(project,rev)
);
CREATE TABLE receipts(
 actor text NOT NULL REFERENCES principals, scope text NOT NULL, op text NOT NULL,
 key uuid NOT NULL, fingerprint text NOT NULL, project uuid NOT NULL REFERENCES projects,
 response jsonb NOT NULL, PRIMARY KEY(actor,scope,op,key)
);
