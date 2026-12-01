ALTER TABLE skill_gap_jobs ADD COLUMN phase TEXT CHECK (phase IN ('MATCHING', 'SKILL_GAPS'));
