-- What a production database holds that a copy must not, planted where people
-- and modules put it. checks.cli-sanitize-<major> looks for every CANARY, and
-- for the partner below, in a dump of the sanitized database.
\set ON_ERROR_STOP 1
UPDATE res_partner
   SET name = 'Ezekiel Canarystolz', complete_name = 'CANARYcorp Works, Ezekiel Canarystolz',
       email = 'zeke@CANARYmail.test', email_normalized = 'zeke@canarymail.test',
       phone = '(717) 768-4431', street = '4417 CANARY Philadelphia Pike', city = 'CANARYville',
       vat = 'CANARYvat', comment = '<p>CANARYnote</p>', ref = 'CANARY1',
       website = 'http://CANARYweb.test', partner_latitude = 40.0431234
 WHERE id = (SELECT partner_id FROM res_users WHERE login = 'admin');
UPDATE res_users SET login = 'zeke@CANARYmail.test' WHERE login = 'admin';
-- The same person twice: both must get the same fake.
UPDATE res_partner SET name = 'Ezekiel Canarystolz', complete_name = 'Ezekiel Canarystolz'
 WHERE id = (SELECT partner_id FROM res_users WHERE login = 'public');
INSERT INTO mail_message (body, message_type, model, res_id, date)
VALUES ('<p>CANARYmessage</p>', 'comment', 'res.partner', 1, now());
INSERT INTO ir_attachment (name, type, index_content) VALUES ('CANARYfile', 'binary', 'CANARYindex');
INSERT INTO ir_config_parameter (key, value) VALUES
  ('x.api_key', 'CANARYkey'), ('x.hook', 'https://CANARYhook.test'), ('x.word', 'canaryword'), ('x.flag', 'True');
INSERT INTO ir_model_data (module, name, model, res_id) VALUES ('__import__', 'CANARYimport', 'res.partner', 1);
CREATE TABLE x_plant_names (id serial PRIMARY KEY, first_name text, last_name text, both_names text, code text UNIQUE);
INSERT INTO x_plant_names (first_name, last_name, both_names, code)
VALUES ('Ezekiel', 'Canarystolz', 'Canarystolz, Ezekiel', 'CNY-41'), ('Naomi', 'Canarystolz', 'Naomi R. Canarystolz', 'CNY-42');
INSERT INTO ir_config_parameter (key, value) VALUES ('auth_totp.policy', 'employee_required');
-- A table no rule and no field of Odoo's knows, with the types text hides in.
CREATE TABLE x_plant (
  id serial PRIMARY KEY, kept text, customer text, required text NOT NULL, short varchar(4) NOT NULL,
  js jsonb, blob bytea, tags text[], birthdate date, day date, amount numeric);
INSERT INTO x_plant (kept, customer, required, short, js, blob, tags, birthdate, day, amount)
VALUES ('a setting', 'Ezekiel Canarystolz', 'CANARYrequired', 'CNRY', '{"a": "CANARYjson"}', 'CANARYblob',
        '{CANARYtag}', '1961-02-03', '2026-05-06', 123.45);
CREATE SCHEMA other;
CREATE TABLE other."odd ""name" (k text NOT NULL);
INSERT INTO other."odd ""name" VALUES ('CANARYodd');
CREATE MATERIALIZED VIEW x_plant_view AS SELECT name FROM res_partner;
SELECT lo_from_bytea(0, 'CANARYlargeobject');
