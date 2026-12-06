# POL-IT-014 Copilot and Power Platform Governance (Demo)

Owner role: Director, Infrastructure and Collaboration. Approved by: VP, Chief Technology Officer.

## What is changing
Copilot agents, Power Automate flows and Power Apps must be built in departmental environments, not in the shared Default environment. Each department receives:
- A Development (Dev) environment for building, testing and refining solutions.
- A Production (Prod) environment for approved, enterprise-ready solutions.
- A fixed allocation of Copilot credits shared across the department's environments and users.

New development or production workloads can no longer be created in the Default environment. Existing workloads in Default remain available only while they are being migrated or retired.

## What owners need to do
Owners receive an inventory of their workloads in the Default environment and must confirm, for each one, whether it will be migrated or retired. Workloads with no identified owner are referred to the department lead for review.

## How to migrate a workload
1. Add the components to a Solution in the source environment.
2. Export the Solution.
3. Import it into the department's Dev environment.
4. Reconfigure connections, connection references, environment variables and permissions.
5. Test the solution fully in the Dev environment.
6. For production workloads, follow the review and promotion process from Dev to Prod.

## Controls
Production environments are governed by Data Loss Prevention (DLP) policies, with controls over ownership and deployment. Workloads that use sensitive connectors (finance, HR, payroll data) require a security review before promotion to Prod.

## Getting help
Contact the Service Desk for maker access, environment questions or credit allocation. The AI Center of Excellence (CoE) runs office hours every Thursday.
