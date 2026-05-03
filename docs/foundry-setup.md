# Foundry Setup

1. Create or access a Foundry Developer Tier project.
2. Create Ontology object types from `foundry/ontology/object_types.json`.
3. Add link types from `foundry/ontology/link_types.json`.
4. Add actions from `foundry/ontology/action_types.json`.
5. Ensure every object type has `classificationMarking`; missions also need `classificationCeiling`.
6. Configure Multipass groups for System 3 operators, reviewers, and administrators.
7. In Developer Console, create an application for this service and grant its service user access to the published Ontology objects, object sets, backing datasets, and action types.
8. Generate the Python OSDK for a backend-service/application-permissions use case and install the generated package into the runtime environment using the command from Developer Console.
9. Configure the gateway with the generated SDK module and Foundry credentials:

```bash
export FOUNDRY_URL=https://<your-enrollment>.palantirfoundry.com
export FOUNDRY_OSDK_MODULE=<generated_python_osdk_package>
export FOUNDRY_CLIENT_ID=<developer-console-client-id>
export FOUNDRY_CLIENT_SECRET=<developer-console-client-secret>
```

For local development only, a short-lived Foundry token can be set as `FOUNDRY_TOKEN` if the generated SDK exposes a supported token auth class. Production should use OAuth client credentials or the compute-module credential flow, not a user token.

10. In a Foundry compute module, enable egress to the Foundry hostname and configure application permissions. Foundry exposes configured app credentials through `CLIENT_ID` and `CLIENT_SECRET`; map those to `FOUNDRY_CLIENT_ID` and `FOUNDRY_CLIENT_SECRET` for this gateway.
11. Start the gateway and check the OSDK boundary:

```bash
curl -H "X-API-Key: $SYSTEM3_API_KEY" \
  http://127.0.0.1:8000/v1/foundry/status
```

A ready response means the generated module imports and the client can be constructed. It does not prove object-level permission until you call the concrete generated OSDK object/action methods for your enrollment.

12. Store credentials in Foundry Secrets Manager, compute-module application credentials, or ignored local env files.
13. Recreate AIP Logic designs from `foundry/aip_logic/`:
   - `scenario_generator`
   - `coa_critic`
   - `lessons_extractor`
   - `enemy_pattern_miner`

Do not upload real mission data, PII, secrets, or classified material.

## Runtime Integration Boundary

The local code does not hard-code generated OSDK class names because those names come from your published Ontology. The dynamic adapter in `src/spire_deploy/osdk/client.py` imports `FOUNDRY_OSDK_MODULE`, constructs `ConfidentialClientAuth`, then constructs `FoundryClient`.

After the generated package is installed, add a thin enrollment-specific wrapper that maps this repo's domain models to generated OSDK types and actions. Keep that wrapper isolated under `src/spire_deploy/osdk/` so local synthetic tests can continue to run without Foundry credentials.
