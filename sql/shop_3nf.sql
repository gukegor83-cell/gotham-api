BEGIN;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;
CREATE SCHEMA shop;
SET LOCAL search_path = shop, public;

CREATE TABLE accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email varchar(320) NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL,
    full_name varchar(200) NOT NULL CHECK (trim(full_name) <> ''),
    phone varchar(32) NOT NULL CHECK (length(phone) >= 5),
    role varchar(16) NOT NULL CHECK (role IN ('USER','ADMIN','OPERATOR')),
    email_confirmed boolean NOT NULL DEFAULT false,
    is_logged_in boolean NOT NULL DEFAULT false,
    is_blocked boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (NOT is_logged_in OR (email_confirmed AND NOT is_blocked))
);

CREATE TABLE products (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sku varchar(50) NOT NULL UNIQUE CHECK (trim(sku) <> ''),
    name varchar(200) NOT NULL CHECK (trim(name) <> ''),
    category varchar(100) NOT NULL CHECK (trim(category) <> ''),
    manufacturer varchar(100) NOT NULL CHECK (trim(manufacturer) <> ''),
    price numeric(12,2) NOT NULL CHECK (price > 0),
    available boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE product_specs (
    product_id uuid REFERENCES products ON DELETE CASCADE,
    spec_name varchar(80) CHECK (trim(spec_name) <> ''),
    text_value varchar(200) CHECK (trim(text_value) <> ''),
    int_value integer,
    PRIMARY KEY (product_id, spec_name),
    CHECK (num_nonnulls(text_value, int_value) = 1)
);
CREATE INDEX spec_search ON product_specs(spec_name, int_value);

CREATE TABLE orders (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    buyer_id uuid NOT NULL REFERENCES accounts ON DELETE RESTRICT,
    recipient_name varchar(200) NOT NULL CHECK (trim(recipient_name) <> ''),
    recipient_phone varchar(32) NOT NULL CHECK (length(recipient_phone) >= 5),
    status varchar(16) NOT NULL DEFAULT 'NEW'
        CHECK (status IN ('NEW','PROCESSING','READY','COMPLETED','CANCELLED')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX orders_buyer ON orders(buyer_id, created_at);

CREATE TABLE order_items (
    order_id uuid REFERENCES orders ON DELETE CASCADE,
    product_id uuid REFERENCES products ON DELETE RESTRICT,
    quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 10000),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price > 0),
    name_at_order varchar(200) NOT NULL CHECK (trim(name_at_order) <> ''),
    PRIMARY KEY(order_id, product_id)
);
CREATE INDEX item_product ON order_items(product_id);

CREATE TABLE invoices (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id uuid NOT NULL UNIQUE REFERENCES orders ON DELETE RESTRICT,
    number varchar(50) NOT NULL UNIQUE CHECK (trim(number) <> ''),
    invoice_date date NOT NULL,
    status varchar(16) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','ISSUED','CANCELLED')),
    cancel_reason varchar(500) CHECK (trim(cancel_reason) <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'CANCELLED') = (cancel_reason IS NOT NULL))
);

CREATE FUNCTION touch_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = clock_timestamp();
    RETURN NEW;
END $$;
CREATE TRIGGER touch BEFORE UPDATE ON accounts FOR EACH ROW EXECUTE FUNCTION touch_row();
CREATE TRIGGER touch BEFORE UPDATE ON products FOR EACH ROW EXECUTE FUNCTION touch_row();
CREATE TRIGGER touch BEFORE UPDATE ON orders FOR EACH ROW EXECUTE FUNCTION touch_row();
CREATE TRIGGER touch BEFORE UPDATE ON invoices FOR EACH ROW EXECUTE FUNCTION touch_row();

CREATE VIEW order_totals AS
SELECT order_id, sum(quantity * unit_price) AS total FROM order_items GROUP BY order_id;

CREATE VIEW invoice_details AS
SELECT i.id AS invoice_id, i.number, i.invoice_date, o.recipient_name, o.recipient_phone,
       l.*, l.unit_price * l.quantity AS line_total, t.total
FROM invoices i JOIN orders o ON o.id = i.order_id
JOIN order_items l ON l.order_id = o.id JOIN order_totals t ON t.order_id = o.id;

-- Учебные записи. Каждый пароль хешируется со своей солью.
INSERT INTO accounts (id,email,password_hash,full_name,phone,role,email_confirmed,is_logged_in)
SELECT ('11111111-1111-4111-8111-11111111' || suffix)::uuid, login || '@shop.example',
       crypt('Study12345!',gen_salt('bf',10)), person,'+375291234567',account_role,true,true
FROM (VALUES ('1101','admin','Администратор магазина','ADMIN'),
             ('1102','operator','Петров Иван Сергеевич','OPERATOR'),
             ('1103','buyer','Иванов Павел Андреевич','USER')) AS a(suffix,login,person,account_role);
INSERT INTO products(id,sku,name,category,manufacturer,price) VALUES
('22222222-2222-4222-8222-222222222201','CPU-5600','Процессор Ryzen 5 5600','Процессоры','AMD',350),
('22222222-2222-4222-8222-222222222202','RAM-16','Оперативная память 16 ГБ','Оперативная память','Kingston',120);
INSERT INTO product_specs VALUES
('22222222-2222-4222-8222-222222222201','socket','AM4',NULL),
('22222222-2222-4222-8222-222222222201','cores',NULL,6),
('22222222-2222-4222-8222-222222222202','type','DDR4',NULL),
('22222222-2222-4222-8222-222222222202','capacityGb',NULL,16);
INSERT INTO orders(id,buyer_id,recipient_name,recipient_phone,status)
SELECT ('33333333-3333-4333-8333-33333333'||suffix)::uuid,id,full_name,phone,state
FROM accounts CROSS JOIN (VALUES ('3301','COMPLETED'),('3302','NEW')) AS v(suffix,state)
WHERE role='USER';
INSERT INTO order_items
SELECT o.id,p.id,CASE WHEN sku='RAM-16' THEN 2 ELSE 1 END,p.price,p.name
FROM orders o CROSS JOIN products p;
INSERT INTO invoices(id,order_id,number,invoice_date,status)
VALUES ('44444444-4444-4444-8444-444444444401','33333333-3333-4333-8333-333333333301',
        'НК-2026-001','2026-12-15','ISSUED');
COMMIT;
