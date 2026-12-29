CREATE TABLE IF NOT EXISTS app_metadata (
    key VARCHAR(100) PRIMARY KEY,
    value TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(160) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    display_name VARCHAR(100),
    status VARCHAR(30) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    clause_name VARCHAR(300) NOT NULL,
    category VARCHAR(50) NOT NULL,
    insurer VARCHAR(120) NOT NULL,
    image_url TEXT,
    description TEXT,
    min_premium DECIMAL(14,2),
    max_premium DECIMAL(14,2),
    target_group VARCHAR(300),
    highlights TEXT[],
    status VARCHAR(30) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_products_category CHECK (category IN ('medical', 'critical_illness', 'accident', 'life'))
);

CREATE TABLE IF NOT EXISTS rate_table_files (
    id UUID PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id),
    file_name VARCHAR(300) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    file_hash VARCHAR(64),
    parser_version VARCHAR(50),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    validation_report JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    activated_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT chk_rate_table_files_status CHECK (status IN ('pending', 'parsed', 'validated', 'active', 'failed'))
);

CREATE TABLE IF NOT EXISTS rate_plans (
    id UUID PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id),
    plan_code VARCHAR(80) NOT NULL,
    plan_name VARCHAR(200) NOT NULL,
    rate_type VARCHAR(50) NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'CNY',
    required_params JSONB NOT NULL DEFAULT '[]'::jsonb,
    optional_params JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_rate_plans_product_code UNIQUE (product_id, plan_code),
    CONSTRAINT chk_rate_plans_status CHECK (status IN ('active', 'inactive')),
    CONSTRAINT chk_rate_plans_type CHECK (rate_type IN (
        'fixed_plan_premium',
        'age_band_plan_premium',
        'per_1000_sum_assured',
        'per_10000_sum_assured',
        'coverage_amount_matrix',
        'rider_rate'
    ))
);

CREATE TABLE IF NOT EXISTS rate_table_items (
    id UUID PRIMARY KEY,
    rate_file_id UUID REFERENCES rate_table_files(id),
    product_id BIGINT NOT NULL REFERENCES products(id),
    plan_code VARCHAR(80) NOT NULL,
    rate_type VARCHAR(50) NOT NULL,
    age_min INT,
    age_max INT,
    gender VARCHAR(20) NOT NULL DEFAULT 'all',
    occupation_class VARCHAR(20) NOT NULL DEFAULT 'all',
    social_security VARCHAR(20) NOT NULL DEFAULT 'all',
    payment_period VARCHAR(50),
    coverage_period VARCHAR(50),
    coverage_amount DECIMAL(14,2),
    deductible DECIMAL(14,2),
    dimensions JSONB NOT NULL DEFAULT '{}'::jsonb,
    rate_value DECIMAL(18,6),
    premium DECIMAL(14,2),
    source_page INT,
    source_table VARCHAR(200),
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_rate_table_items_status CHECK (status IN ('active', 'inactive')),
    CONSTRAINT chk_rate_table_items_gender CHECK (gender IN ('male', 'female', 'unisex', 'all')),
    CONSTRAINT chk_rate_table_items_social_security CHECK (social_security IN ('yes', 'no', 'all')),
    CONSTRAINT chk_rate_table_items_non_negative CHECK (
        (rate_value IS NULL OR rate_value >= 0)
        AND (premium IS NULL OR premium >= 0)
    )
);

CREATE TABLE IF NOT EXISTS premium_quotes (
    id UUID PRIMARY KEY,
    user_id BIGINT REFERENCES users(id),
    product_id BIGINT NOT NULL REFERENCES products(id),
    request_params JSONB NOT NULL,
    result JSONB NOT NULL,
    total_premium DECIMAL(14,2) NOT NULL,
    pricing_mode VARCHAR(30) NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_premium_quotes_pricing_mode CHECK (pricing_mode IN ('table', 'demo_formula'))
);

CREATE TABLE IF NOT EXISTS orders (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    thread_id UUID,
    order_number VARCHAR(40) NOT NULL UNIQUE,
    confirmation_id VARCHAR(60) UNIQUE,
    idempotency_key VARCHAR(160) UNIQUE,
    items JSONB NOT NULL,
    quote_ids UUID[] NOT NULL DEFAULT '{}',
    total_premium DECIMAL(14,2) NOT NULL,
    recommendation_snapshot JSONB,
    status VARCHAR(30) NOT NULL DEFAULT 'pending_payment',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_orders_status CHECK (status IN ('pending_payment', 'pending_policy', 'paid', 'completed', 'cancelled'))
);

CREATE TABLE IF NOT EXISTS claims (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    product_id BIGINT REFERENCES products(id),
    claim_type VARCHAR(50) NOT NULL,
    amount DECIMAL(14,2),
    description TEXT,
    status VARCHAR(30) NOT NULL DEFAULT 'submitted',
    submitted_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_claims_type CHECK (claim_type IN ('medical', 'accident', 'critical_illness', 'life')),
    CONSTRAINT chk_claims_status CHECK (status IN ('submitted', 'reviewing', 'approved', 'rejected', 'paid'))
);

CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);

CREATE INDEX IF NOT EXISTS idx_products_status ON products(status);

CREATE INDEX IF NOT EXISTS idx_rate_items_lookup
    ON rate_table_items(product_id, plan_code, age_min, age_max, gender, payment_period, coverage_period, status);

CREATE INDEX IF NOT EXISTS idx_rate_items_dimensions ON rate_table_items USING GIN(dimensions);

CREATE INDEX IF NOT EXISTS idx_premium_quotes_user ON premium_quotes(user_id);

CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);

CREATE INDEX IF NOT EXISTS idx_orders_idempotency ON orders(idempotency_key);

CREATE INDEX IF NOT EXISTS idx_claims_user ON claims(user_id);

ALTER TABLE orders
    ADD COLUMN IF NOT EXISTS idempotency_fingerprint VARCHAR(64);

CREATE TABLE IF NOT EXISTS product_pricing_schemas (
    id UUID PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id),
    scenario VARCHAR(80) NOT NULL DEFAULT 'premium_by_coverage',
    schema_version VARCHAR(80) NOT NULL,
    schema_json JSONB NOT NULL,
    schema_hash VARCHAR(64),
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    activated_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT uk_product_pricing_schema_version UNIQUE (product_id, scenario, schema_version),
    CONSTRAINT chk_product_pricing_schemas_status CHECK (status IN ('draft', 'active', 'inactive'))
);

CREATE TABLE IF NOT EXISTS insurer_api_adapters (
    id UUID PRIMARY KEY,
    insurer_code VARCHAR(80) NOT NULL UNIQUE,
    adapter_type VARCHAR(40) NOT NULL,
    adapter_name VARCHAR(120) NOT NULL,
    base_url VARCHAR(500),
    auth_type VARCHAR(40) NOT NULL DEFAULT 'none',
    config JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_insurer_api_adapters_type CHECK (adapter_type IN ('mock', 'http')),
    CONSTRAINT chk_insurer_api_adapters_status CHECK (status IN ('active', 'inactive'))
);

CREATE TABLE IF NOT EXISTS product_pricing_bindings (
    id UUID PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id),
    pricing_schema_id UUID NOT NULL REFERENCES product_pricing_schemas(id),
    adapter_id UUID NOT NULL REFERENCES insurer_api_adapters(id),
    external_product_code VARCHAR(120) NOT NULL,
    api_code VARCHAR(120) NOT NULL,
    field_mapping JSONB NOT NULL DEFAULT '{}'::jsonb,
    response_mapping JSONB NOT NULL DEFAULT '{}'::jsonb,
    mock_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_product_pricing_bindings_status CHECK (status IN ('active', 'inactive'))
);

ALTER TABLE premium_quotes
    ADD COLUMN IF NOT EXISTS pricing_schema_id UUID REFERENCES product_pricing_schemas(id),
    ADD COLUMN IF NOT EXISTS schema_version VARCHAR(80),
    ADD COLUMN IF NOT EXISTS adapter_id UUID REFERENCES insurer_api_adapters(id),
    ADD COLUMN IF NOT EXISTS answers JSONB,
    ADD COLUMN IF NOT EXISTS external_request JSONB,
    ADD COLUMN IF NOT EXISTS external_response JSONB;

ALTER TABLE premium_quotes DROP CONSTRAINT IF EXISTS chk_premium_quotes_pricing_mode;

ALTER TABLE premium_quotes
    ADD CONSTRAINT chk_premium_quotes_pricing_mode CHECK (
        pricing_mode IN ('table', 'demo_formula', 'mock_adapter', 'insurer_api', 'local_fallback')
    );

CREATE INDEX IF NOT EXISTS idx_product_pricing_schemas_product
    ON product_pricing_schemas(product_id, scenario, status);

CREATE INDEX IF NOT EXISTS idx_product_pricing_bindings_product
    ON product_pricing_bindings(product_id, status);

CREATE TABLE IF NOT EXISTS insurance_plans (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    plan_name VARCHAR(120) NOT NULL,
    summary TEXT,
    insured_profile JSONB NOT NULL DEFAULT '{}'::jsonb,
    annual_premium_budget DECIMAL(14, 2),
    status VARCHAR(30) NOT NULL DEFAULT 'uninsured',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_insurance_plans_budget
        CHECK (annual_premium_budget IS NULL OR annual_premium_budget >= 0),
    CONSTRAINT chk_insurance_plans_status
        CHECK (status IN ('uninsured', 'applying', 'insured'))
);

CREATE TABLE IF NOT EXISTS insurance_plan_items (
    id UUID PRIMARY KEY,
    plan_id UUID NOT NULL REFERENCES insurance_plans(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(id),
    priority INT NOT NULL DEFAULT 1 CHECK (priority >= 1),
    recommendation_reason TEXT,
    annual_premium_budget DECIMAL(14, 2),
    status VARCHAR(30) NOT NULL DEFAULT 'uninsured',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_insurance_plan_items_budget
        CHECK (annual_premium_budget IS NULL OR annual_premium_budget >= 0),
    CONSTRAINT chk_insurance_plan_items_status
        CHECK (status IN ('uninsured', 'insured')),
    CONSTRAINT uk_insurance_plan_items_plan_product
        UNIQUE (plan_id, product_id)
);

CREATE INDEX IF NOT EXISTS idx_insurance_plans_user
    ON insurance_plans(user_id, status);

CREATE INDEX IF NOT EXISTS idx_insurance_plan_items_plan
    ON insurance_plan_items(plan_id, status);

CREATE TABLE IF NOT EXISTS policies (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    product_id BIGINT NOT NULL REFERENCES products(id),
    policy_number VARCHAR(60) NOT NULL UNIQUE,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    effective_at TIMESTAMP WITH TIME ZONE NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_policies_status
        CHECK (status IN ('pending', 'active', 'expired', 'terminated'))
);

ALTER TABLE claims
    ADD COLUMN IF NOT EXISTS policy_id UUID REFERENCES policies(id),
    ADD COLUMN IF NOT EXISTS claim_number VARCHAR(60);

CREATE UNIQUE INDEX IF NOT EXISTS uk_claims_claim_number
    ON claims(claim_number)
    WHERE claim_number IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_policies_user_status_effective
    ON policies(user_id, status, effective_at DESC);

CREATE INDEX IF NOT EXISTS idx_claims_user_policy_updated
    ON claims(user_id, policy_id, updated_at DESC);

ALTER TABLE policies
    ADD COLUMN IF NOT EXISTS application_no VARCHAR(60),
    ADD COLUMN IF NOT EXISTS holder_name VARCHAR(80),
    ADD COLUMN IF NOT EXISTS insured_name VARCHAR(80),
    ADD COLUMN IF NOT EXISTS insured_id_no_masked VARCHAR(40),
    ADD COLUMN IF NOT EXISTS insured_phone VARCHAR(40),
    ADD COLUMN IF NOT EXISTS coverage_amount NUMERIC(14, 2),
    ADD COLUMN IF NOT EXISTS premium_amount NUMERIC(14, 2),
    ADD COLUMN IF NOT EXISTS payment_frequency VARCHAR(30),
    ADD COLUMN IF NOT EXISTS beneficiary JSONB,
    ADD COLUMN IF NOT EXISTS policy_snapshot JSONB,
    ADD COLUMN IF NOT EXISTS coverage_snapshot JSONB,
    ADD COLUMN IF NOT EXISTS paid_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS issued_at TIMESTAMP WITH TIME ZONE;

CREATE UNIQUE INDEX IF NOT EXISTS uk_policies_application_no
    ON policies(application_no)
    WHERE application_no IS NOT NULL;
