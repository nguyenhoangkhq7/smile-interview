-- The full rubric, including at_target, is stored in application_profiles.blueprint_json.
ALTER TABLE profile_criteria DROP COLUMN at_target_anchor RESTRICT;
