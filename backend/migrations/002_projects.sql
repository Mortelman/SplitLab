ALTER TABLE projects ADD COLUMN IF NOT EXISTS name text NOT NULL DEFAULT 'Форма';
ALTER TABLE projects ADD COLUMN IF NOT EXISTS template text NOT NULL DEFAULT 'school';
ALTER TABLE projects ADD COLUMN IF NOT EXISTS app_origin text;
UPDATE projects SET app_origin=origin WHERE app_origin IS NULL;
ALTER TABLE projects ALTER COLUMN app_origin SET NOT NULL;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE experiments ADD COLUMN IF NOT EXISTS page_url text;
UPDATE experiments e SET page_url=p.origin||p.path FROM projects p
    WHERE p.id=e.project AND e.page_url IS NULL;
ALTER TABLE experiments ALTER COLUMN page_url SET NOT NULL;
