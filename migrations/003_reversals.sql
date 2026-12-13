ALTER TABLE transactions
    ADD COLUMN reverses_transaction_id BIGINT UNIQUE REFERENCES transactions(id);