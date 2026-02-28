-- S&P 500 seed data (minimal sample for testing)
-- ------------------------------------------------
-- This is a small sample.  For production use, load the full
-- historical membership from a data provider.
--
-- Full historical data sources:
--   - https://github.com/fja05680/sp500  (free, community-maintained)
--   - Bloomberg / Refinitiv (commercial)
--
-- Usage:
--   psql -U trading -d trading -f trading_platform/db/seeds/sp500_seed.sql

INSERT INTO index_membership (index_name, symbol, added_date, removed_date, notes)
VALUES
    -- Long-term members (still in index)
    ('SP500', 'AAPL',  '1982-11-30', NULL,         'Apple Inc.'),
    ('SP500', 'MSFT',  '1994-06-01', NULL,         'Microsoft Corp.'),
    ('SP500', 'AMZN',  '2005-11-18', NULL,         'Amazon.com Inc.'),
    ('SP500', 'GOOG',  '2006-03-31', NULL,         'Alphabet Inc. (Class C)'),
    ('SP500', 'META',  '2013-12-23', NULL,         'Meta Platforms Inc.'),
    ('SP500', 'NVDA',  '2001-11-30', NULL,         'NVIDIA Corp.'),
    ('SP500', 'TSLA',  '2020-12-21', NULL,         'Tesla Inc.'),
    ('SP500', 'BRK.B', '1997-01-02', NULL,         'Berkshire Hathaway Inc.'),
    ('SP500', 'JPM',   '1975-01-01', NULL,         'JPMorgan Chase & Co.'),
    ('SP500', 'JNJ',   '1973-01-01', NULL,         'Johnson & Johnson'),
    ('SP500', 'V',     '2009-03-19', NULL,         'Visa Inc.'),
    ('SP500', 'PG',    '1957-03-04', NULL,         'Procter & Gamble Co.'),
    ('SP500', 'UNH',   '1994-07-01', NULL,         'UnitedHealth Group Inc.'),
    ('SP500', 'HD',    '1988-03-01', NULL,         'Home Depot Inc.'),
    ('SP500', 'MA',    '2008-07-01', NULL,         'Mastercard Inc.'),
    ('SP500', 'XOM',   '1957-03-04', NULL,         'Exxon Mobil Corp.'),
    ('SP500', 'CVX',   '1957-03-04', NULL,         'Chevron Corp.'),
    ('SP500', 'LLY',   '1970-01-01', NULL,         'Eli Lilly and Co.'),
    ('SP500', 'ABBV',  '2013-01-02', NULL,         'AbbVie Inc.'),
    ('SP500', 'MRK',   '1957-03-04', NULL,         'Merck & Co. Inc.'),

    -- Removed members (survivorship bias examples)
    ('SP500', 'ENRN',  '1999-11-01', '2001-11-30', 'Enron Corp. — bankruptcy 2001'),
    ('SP500', 'LEHM',  '1996-01-01', '2008-09-15', 'Lehman Brothers — bankruptcy 2008'),
    ('SP500', 'WCOM',  '1999-06-01', '2002-07-22', 'WorldCom — bankruptcy 2002'),
    ('SP500', 'GM',    '1957-03-04', '2009-06-01', 'General Motors — bankruptcy 2009'),
    ('SP500', 'GM',    '2013-09-16', NULL,         'General Motors — re-added 2013'),
    ('SP500', 'C',     '1988-01-01', '2009-01-01', 'Citigroup — removed during crisis'),
    ('SP500', 'C',     '2009-06-01', NULL,         'Citigroup — re-added 2009'),
    ('SP500', 'AIG',   '1999-01-01', '2008-09-22', 'AIG — removed during crisis'),
    ('SP500', 'AIG',   '2009-01-01', NULL,         'AIG — re-added 2009'),
    ('SP500', 'YHOO',  '1999-12-01', '2017-06-16', 'Yahoo! — acquired by Verizon 2017')
ON CONFLICT (index_name, symbol, added_date) DO NOTHING;


-- FTSE 100 seed data (minimal sample)
INSERT INTO index_membership (index_name, symbol, added_date, removed_date, notes)
VALUES
    ('FTSE100', 'SHEL',  '1984-01-03', NULL,         'Shell plc'),
    ('FTSE100', 'AZN',   '1984-01-03', NULL,         'AstraZeneca plc'),
    ('FTSE100', 'HSBA',  '1984-01-03', NULL,         'HSBC Holdings plc'),
    ('FTSE100', 'ULVR',  '1984-01-03', NULL,         'Unilever plc'),
    ('FTSE100', 'BP',    '1984-01-03', NULL,         'BP plc'),
    ('FTSE100', 'GSK',   '1984-01-03', NULL,         'GSK plc'),
    ('FTSE100', 'RIO',   '1984-01-03', NULL,         'Rio Tinto plc'),
    ('FTSE100', 'DGE',   '1984-01-03', NULL,         'Diageo plc'),
    ('FTSE100', 'LSEG',  '2001-01-01', NULL,         'London Stock Exchange Group'),
    ('FTSE100', 'BARC',  '1984-01-03', NULL,         'Barclays plc'),
    -- Removed
    ('FTSE100', 'COBR',  '2000-01-01', '2002-06-01', 'Cobham plc — delisted'),
    ('FTSE100', 'MKS',   '1984-01-03', '2019-09-01', 'Marks & Spencer — relegated'),
    ('FTSE100', 'MKS',   '2021-09-01', NULL,         'Marks & Spencer — re-promoted')
ON CONFLICT (index_name, symbol, added_date) DO NOTHING;
