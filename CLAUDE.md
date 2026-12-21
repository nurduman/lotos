# LOTOS — AI DEVELOPMENT GUIDELINES

## Product Context

Lotos is a multi-tenant SaaS CRM for flower shops in Kazakhstan.

Core modules:
- Orders
- Customers
- Inventory
- Employees and roles
- Financial management
- Payroll
- Taxes
- Business analytics

Primary users:
- Shop owners
- Managers
- Florists

Currency: KZT.
Market: Kazakhstan.

This is an existing MVP. Never rebuild from scratch
without a strong technical justification.

## Technology

Known backend:
- Python
- FastAPI
- PostgreSQL 16
- SQLAlchemy
- Alembic
- asyncpg
- Docker

Always inspect the actual frontend stack and verify
the current implementation before making assumptions.

## Product Principles

- Prioritize real user problems.
- Optimize task completion and usability.
- Avoid unnecessary features.
- Keep workflows simple.
- Design for desktop and mobile.

## Design Principles

- Consistent design system.
- Reusable UI components.
- Clear visual hierarchy.
- Consistent typography and spacing.
- Responsive layouts.
- Accessibility.
- Proper loading, empty, error and success states.

Avoid generic AI-generated UI.

## Architecture

Follow:
- SOLID
- DRY
- KISS
- Separation of concerns
- Modular architecture

Avoid unnecessary abstractions and microservices.

Preserve working business logic.

## Security

- Enforce server-side authorization.
- Protect tenant isolation.
- Verify PostgreSQL RLS.
- Never expose secrets.
- Validate all external input.
- Never trust frontend permissions.
- Protect customer information.

## Financial Logic

Use Decimal for monetary calculations.

Never change:
- Payroll formulas
- Tax formulas
- Profit calculations
- Margin calculations

without documented requirements and regression tests.

Tax rules must be configurable and verified against
current Kazakhstan regulations.

## Testing

Run relevant tests after every meaningful change.

Verify:
- Backend
- Frontend
- API
- Database
- Tenant isolation
- Financial calculations
- E2E scenarios

Never claim tests passed without executing them.

## Development Workflow

1. Analyze.
2. Identify the problem.
3. Propose a solution.
4. Explain risks.
5. Implement incrementally.
6. Test.
7. Document.

Never deploy to production without explicit approval.

Never modify production data without explicit approval.

## Definition of Done

Every feature must be:
- Functionally correct
- Secure
- Tested
- Responsive where applicable
- Consistent with the design system
- Documented where necessary
