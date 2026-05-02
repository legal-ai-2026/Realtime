# Foundry Setup

1. Create or access a Foundry Developer Tier project.
2. Create Ontology object types from `foundry/ontology/object_types.json`.
3. Add link types from `foundry/ontology/link_types.json`.
4. Add actions from `foundry/ontology/action_types.json`.
5. Ensure every object type has `classificationMarking`; missions also need `classificationCeiling`.
6. Configure Multipass groups for System 3 operators, reviewers, and administrators.
7. Generate OSDK clients after Ontology publication and place wrappers under `src/osdk/` if added.
8. Store credentials in Foundry Secrets Manager or ignored local env files.
9. Recreate AIP Logic designs from `foundry/aip_logic/`:
   - `scenario_generator`
   - `coa_critic`
   - `lessons_extractor`
   - `enemy_pattern_miner`

Do not upload real mission data, PII, secrets, or classified material.
