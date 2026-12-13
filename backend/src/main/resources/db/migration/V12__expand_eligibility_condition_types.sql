-- Keep historical conditions and allow the new eligibility report types.
ALTER TABLE profile_eligibility_conditions
    DROP CONSTRAINT profile_eligibility_conditions_condition_type_check,
    ADD CONSTRAINT profile_eligibility_conditions_condition_type_check
        CHECK (condition_type IN ('education', 'gpa', 'experience', 'manual',
                                  'certification', 'language', 'academic_status', 'group'));
