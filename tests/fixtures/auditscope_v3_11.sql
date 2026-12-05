PRAGMA foreign_keys=OFF;
BEGIN TRANSACTION;
CREATE TABLE engagements (
    engagement_id   INTEGER PRIMARY KEY,
    group_name      TEXT, financial_year INTEGER, currency TEXT,
    industry        TEXT, risk_level TEXT, prepared_by TEXT, reviewed_by TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);
INSERT INTO engagements VALUES(1,'ABC Holdings Ltd',2026,'AUD','Technology','Medium','J. Auditor','S. Manager','2026-12-05 02:44:22');
CREATE TABLE materiality_versions (
    version_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    engagement_id   INTEGER, benchmark_type TEXT, benchmark_amount REAL,
    percentage REAL, adjustment_factor REAL, te_percentage REAL, sad_percentage REAL,
    pm REAL, te REAL, sad REAL, reason_for_revision TEXT,
    is_active INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')),
    created_by TEXT
);
INSERT INTO materiality_versions VALUES(1,1,'PBT',4200000.0,0.05000000000000000277,1.0,0.6500000000000000222,0.05000000000000000277,210000.0,136500.0,10500.0,'V1 Initial planning',0,'2026-12-05 02:44:22',NULL);
INSERT INTO materiality_versions VALUES(2,1,'PBT',3900000.0,0.05000000000000000277,1.0,0.6500000000000000222,0.05000000000000000277,195000.0,126750.0,9750.0,'V2 After audit adjustment',1,'2026-12-05 02:44:22',NULL);
CREATE TABLE scoping_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    run_at TEXT DEFAULT (datetime('now')), run_by TEXT,
    materiality_version_id INTEGER, te REAL, sad REAL,
    full_scope_components INTEGER, accounts_to_test INTEGER, note TEXT
);
INSERT INTO scoping_runs VALUES(1,1,'2026-12-05 02:44:22','system',2,126750.0,9750.0,2,13,NULL);
CREATE TABLE components (
    entity_id INTEGER PRIMARY KEY, engagement_id INTEGER, entity_name TEXT,
    revenue REAL, pbt REAL, assets REAL, liabilities REAL, risk_rating TEXT,
    prior_year_adjustment REAL,
    contribution_pct REAL, scope_decision TEXT, scope_reason TEXT
);
INSERT INTO components VALUES(101,1,'ABC Tech Pty (AU)',42000000.0,3100000.0,38000000.0,15000000.0,'Medium',120000.0,68.40000000000000569,'Full Scope','Contribution 68.4% exceeds 15% (revenue 57.1% / PBT 68.4%); full-scope audit required');
INSERT INTO components VALUES(102,1,'ABC Cloud Services (US)',18000000.0,900000.0,12000000.0,6000000.0,'High',0.0,24.5,'Full Scope','Contribution 24.5% exceeds 15% (revenue 24.5% / PBT 19.9%); full-scope audit required');
INSERT INTO components VALUES(103,1,'ABC Logistics (SG)',9000000.0,350000.0,7000000.0,4000000.0,'Medium',0.0,12.19999999999999929,'Specific Scope','Contribution 12.2% falls within the 5%-15% range');
INSERT INTO components VALUES(104,1,'ABC Ventures (HK)',3000000.0,120000.0,2500000.0,1500000.0,'High',45000.0,4.099999999999999644,'Specific Scope','High risk rating (contribution 4.1%); specific-scope audit required');
INSERT INTO components VALUES(105,1,'ABC Support Co (AU)',1500000.0,60000.0,900000.0,400000.0,'Low',0.0,2.0,'Analytical Review','Contribution 2.0% below 5% and risk not high; analytical review is sufficient');
CREATE TABLE accounts (
    account_id INTEGER PRIMARY KEY, entity_id INTEGER, account_code TEXT,
    account_name TEXT, account_type TEXT, balance REAL, movement REAL,
    risk_rating TEXT,
    testing_required INTEGER, testing_type TEXT, testing_reason TEXT
);
INSERT INTO accounts VALUES(1,101,'REV4000','Revenue','Revenue',42000000.0,42000000.0,'High',1,'Target + NSS','High risk and exceeds TE 126,750; focused testing + sampling');
INSERT INTO accounts VALUES(2,101,'AR1200','Accounts Receivable','Asset',8500000.0,3200000.0,'Medium',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
INSERT INTO accounts VALUES(3,101,'CASH1000','Cash and Bank','Asset',5200000.0,1800000.0,'Medium',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
INSERT INTO accounts VALUES(4,101,'EXP6000','Operating Expenses','Expense',9000000.0,9000000.0,'Low',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
INSERT INTO accounts VALUES(5,101,'TAX2300','Income Tax Payable','Liability',90000.0,90000.0,'High',1,'Specific','High risk (balance 90,000 below TE); perform specific targeted procedures');
INSERT INTO accounts VALUES(6,102,'REV4000','Revenue','Revenue',18000000.0,18000000.0,'High',1,'Target + NSS','High risk and exceeds TE 126,750; focused testing + sampling');
INSERT INTO accounts VALUES(7,102,'AR1200','Accounts Receivable','Asset',4100000.0,1500000.0,'High',1,'Target + NSS','High risk and exceeds TE 126,750; focused testing + sampling');
INSERT INTO accounts VALUES(8,102,'EXP6000','Operating Expenses','Expense',6300000.0,6300000.0,'Medium',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
INSERT INTO accounts VALUES(9,103,'REV4000','Revenue','Revenue',9000000.0,9000000.0,'Medium',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
INSERT INTO accounts VALUES(10,103,'AR1200','Accounts Receivable','Asset',1800000.0,700000.0,'Medium',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
INSERT INTO accounts VALUES(11,104,'REV4000','Revenue','Revenue',3000000.0,3000000.0,'High',1,'Target + NSS','High risk and exceeds TE 126,750; focused testing + sampling');
INSERT INTO accounts VALUES(12,104,'EXP6000','Operating Expenses','Expense',1200000.0,1200000.0,'Medium',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
INSERT INTO accounts VALUES(13,105,'EXP6000','Operating Expenses','Expense',900000.0,900000.0,'Low',1,'Target + NSS','Balance/movement exceeds TE 126,750; transactional account -> target + non-statistical sampling');
CREATE TABLE transactions (
    transaction_id INTEGER PRIMARY KEY, entity_id INTEGER, account_code TEXT,
    transaction_date TEXT, document_number TEXT, invoice_number TEXT,
    contract_number TEXT, bank_reference_number TEXT, counterparty_id TEXT,
    amount REAL, currency TEXT, debit_account TEXT, credit_account TEXT,
    transaction_hash TEXT
);
INSERT INTO transactions VALUES(1,101,'REV4000','2026-09-17','DOC-0001','INV-1000','C-1000','BR-1000','CUST-02',12482.54999999999928,'AUD','AR1200','REV4000','TXN-A4D671AD967731B5');
INSERT INTO transactions VALUES(2,101,'REV4000','2026-10-20','DOC-0002','INV-1001','C-1001','BR-1001','CUST-09',79802.53999999999359,'AUD','AR1200','REV4000','TXN-D633D5352460F123');
INSERT INTO transactions VALUES(3,101,'REV4000','2026-10-18','DOC-0003','INV-1002','C-1002','BR-1002','CUST-08',39014.12000000000262,'AUD','AR1200','REV4000','TXN-402BA84ED44D3669');
INSERT INTO transactions VALUES(4,101,'REV4000','2026-10-15','DOC-0004','INV-1003','C-1003','BR-1003','CUST-04',68090.27999999999884,'AUD','AR1200','REV4000','TXN-E65E29B22F62D56A');
INSERT INTO transactions VALUES(5,101,'REV4000','2026-02-04','DOC-0005','INV-1004','C-1004','BR-1004','CUST-05',2223.070000000000164,'AUD','AR1200','REV4000','TXN-90EC76010203A0FC');
INSERT INTO transactions VALUES(6,101,'REV4000','2026-08-01','DOC-0006','INV-1005','C-1005','BR-1005','CUST-08',73875.0,'AUD','AR1200','REV4000','TXN-63BE1120F86A1B9F');
INSERT INTO transactions VALUES(7,101,'REV4000','2026-04-13','DOC-0007','INV-1006','C-1006','BR-1006','CUST-05',61786.2300000000032,'AUD','AR1200','REV4000','TXN-28DFB249D9034B02');
INSERT INTO transactions VALUES(8,101,'REV4000','2026-06-26','DOC-0008','INV-1007','C-1007','BR-1007','CUST-07',32593.88999999999942,'AUD','AR1200','REV4000','TXN-212A7D266AEB09AE');
INSERT INTO transactions VALUES(9,101,'REV4000','2026-09-21','DOC-0009','INV-1008','C-1008','BR-1008','CUST-02',89969.74000000000524,'AUD','AR1200','REV4000','TXN-8F8C8F7347034A61');
INSERT INTO transactions VALUES(10,101,'REV4000','2026-02-18','DOC-0010','INV-1009','C-1009','BR-1009','CUST-09',65633.85000000000583,'AUD','AR1200','REV4000','TXN-C1AB6E41152A6F3F');
INSERT INTO transactions VALUES(11,101,'REV4000','2026-08-05','DOC-0011','INV-1010','C-1010','BR-1010','CUST-05',27706.72000000000116,'AUD','AR1200','REV4000','TXN-FF26C67B195A5575');
INSERT INTO transactions VALUES(12,101,'REV4000','2026-12-12','DOC-0012','INV-1011','C-1011','BR-1011','CUST-06',4177.060000000000401,'AUD','AR1200','REV4000','TXN-958CC8273F7752BA');
INSERT INTO transactions VALUES(13,101,'REV4000','2026-02-13','DOC-0013','INV-1012','C-1012','BR-1012','CUST-09',42574.37999999999738,'AUD','AR1200','REV4000','TXN-9D285ABFB01B5348');
INSERT INTO transactions VALUES(14,101,'REV4000','2026-02-14','DOC-0014','INV-1013','C-1013','BR-1013','CUST-09',45864.05000000000292,'AUD','AR1200','REV4000','TXN-C8EBC1AB6F95F3BC');
INSERT INTO transactions VALUES(15,101,'REV4000','2026-06-20','DOC-0015','INV-1900','C-1900','BR-1900','CUST-02',180500.75,'AUD','AR1200','REV4000','TXN-95429948D500EC5B');
INSERT INTO transactions VALUES(16,101,'REV4000','2026-12-31','DOC-0016','INV-1901','C-1901','BR-1901','CUST-03',320180.4000000000232,'AUD','AR1200','REV4000','TXN-1B03E3A1A259838A');
INSERT INTO transactions VALUES(17,101,'REV4000','2026-12-31','DOC-0017','INV-1902','C-1902','BR-1902','CUST-04',68000.0,'AUD','AR1200','REV4000','TXN-919E5AC49E09D80F');
INSERT INTO transactions VALUES(18,101,'REV4000','2026-03-15','DOC-0018','INV-1001','C-500','BR-900','CUST-01',250000.0,'AUD','AR1200','REV4000','TXN-36FB2EE0DC899FBC');
INSERT INTO transactions VALUES(19,101,'AR1200','2026-03-15','DOC-0019','INV-1001','C-500','BR-900','CUST-01',250000.0,'AUD','AR1200','REV4000','TXN-36FB2EE0DC899FBC');
INSERT INTO transactions VALUES(20,101,'AR1200','2026-10-16','DOC-0020','AR-2000','C-2000','BR-2000','CUST-07',55130.15000000000145,'AUD','CASH1000','AR1200','TXN-82B9D2AA26D2FF84');
INSERT INTO transactions VALUES(21,101,'AR1200','2026-05-14','DOC-0021','AR-2001','C-2001','BR-2001','CUST-08',31507.54000000000087,'AUD','CASH1000','AR1200','TXN-266DB915308EC991');
INSERT INTO transactions VALUES(22,101,'AR1200','2026-01-19','DOC-0022','AR-2002','C-2002','BR-2002','CUST-04',46300.83999999999651,'AUD','CASH1000','AR1200','TXN-32008B1279D50BB5');
INSERT INTO transactions VALUES(23,101,'AR1200','2026-01-23','DOC-0023','AR-2003','C-2003','BR-2003','CUST-09',53379.23999999999797,'AUD','CASH1000','AR1200','TXN-2C01EC327CD05FDD');
INSERT INTO transactions VALUES(24,101,'AR1200','2026-02-23','DOC-0024','AR-2004','C-2004','BR-2004','CUST-07',28997.36000000000058,'AUD','CASH1000','AR1200','TXN-36EEEF45CF125BD6');
INSERT INTO transactions VALUES(25,101,'AR1200','2026-08-08','DOC-0025','AR-2005','C-2005','BR-2005','CUST-02',38160.22000000000116,'AUD','CASH1000','AR1200','TXN-B6615278E732F9D9');
INSERT INTO transactions VALUES(26,101,'EXP6000','2026-08-22','DOC-0026','INV-3000','C-3000','BR-3000','SUP-25',28809.3100000000013,'AUD','EXP6000','CASH1000','TXN-C7AD86F3B7636ECA');
INSERT INTO transactions VALUES(27,101,'EXP6000','2026-09-09','DOC-0027','INV-3001','C-3001','BR-3001','SUP-22',27054.34999999999855,'AUD','EXP6000','CASH1000','TXN-059D0AA58D03002B');
INSERT INTO transactions VALUES(28,101,'EXP6000','2026-05-18','DOC-0028','INV-3002','C-3002','BR-3002','SUP-25',32351.86000000000058,'AUD','EXP6000','CASH1000','TXN-88F097EBC895191A');
INSERT INTO transactions VALUES(29,101,'EXP6000','2026-07-14','DOC-0029','INV-3003','C-3003','BR-3003','SUP-16',12339.46999999999935,'AUD','EXP6000','CASH1000','TXN-C4F32ED7E465DFBF');
INSERT INTO transactions VALUES(30,101,'EXP6000','2026-05-01','DOC-0030','INV-3004','C-3004','BR-3004','SUP-11',6673.869999999999891,'AUD','EXP6000','CASH1000','TXN-B2D8E629A2915594');
INSERT INTO transactions VALUES(31,101,'EXP6000','2026-10-15','DOC-0031','INV-3005','C-3005','BR-3005','SUP-25',14909.48999999999979,'AUD','EXP6000','CASH1000','TXN-2F5E4C1688B8D894');
INSERT INTO transactions VALUES(32,101,'EXP6000','2026-04-09','DOC-0032','INV-3006','C-3006','BR-3006','SUP-25',19092.91999999999825,'AUD','EXP6000','CASH1000','TXN-8953303E4A0004B1');
INSERT INTO transactions VALUES(33,101,'EXP6000','2026-08-26','DOC-0033','INV-3007','C-3007','BR-3007','SUP-23',22667.25,'AUD','EXP6000','CASH1000','TXN-8877540111CA3848');
INSERT INTO transactions VALUES(34,101,'EXP6000','2026-01-27','DOC-0034','INV-3300','C-330','BR-3300','SUP-09',15000.0,'AUD','EXP6000','CASH1000','TXN-80F757EBB852D77D');
INSERT INTO transactions VALUES(35,101,'EXP6000','2026-05-11','DOC-0035','INV-3310','C-331','BR-3310','SUP-09',15000.0,'AUD','EXP6000','CASH1000','TXN-9A5351D4E7B4E6E6');
INSERT INTO transactions VALUES(36,101,'EXP6000','2026-08-26','DOC-0036','INV-3320','C-332','BR-3320','SUP-09',15000.0,'AUD','EXP6000','CASH1000','TXN-01EFD2501941390B');
INSERT INTO transactions VALUES(37,101,'EXP6000','2026-08-01','DOC-0037','INV-3002','C-777','BR-777','SUP-11',42000.0,'AUD','EXP6000','CASH1000','TXN-F5AE824FA90405FD');
INSERT INTO transactions VALUES(38,101,'EXP6000','2026-04-18','DOC-0038','INV-3999',NULL,'BR-3999','SUP-12',800000.0,'AUD','EXP6000','CASH1000','TXN-F0DD066B2B2B29B7');
INSERT INTO transactions VALUES(39,102,'REV4000','2026-11-30','DOC-0039','INV-4001','C-700','BR-909','CUST-05',900300.0999999999768,'AUD','AR1200','REV4000','TXN-167168CA863CAEC2');
INSERT INTO transactions VALUES(40,102,'AR1200','2026-11-30','DOC-0040','INV-4001','C-700','BR-909','CUST-05',900300.0999999999768,'AUD','AR1200','REV4000','TXN-167168CA863CAEC2');
INSERT INTO transactions VALUES(41,102,'REV4000','2026-02-15','DOC-0041','INV-4010','C-4000','BR-4000','CUST-09',30694.93000000000029,'AUD','AR1200','REV4000','TXN-F67E332E75BC11C3');
INSERT INTO transactions VALUES(42,102,'REV4000','2026-03-14','DOC-0042','INV-4011','C-4001','BR-4001','CUST-08',103594.7400000000052,'AUD','AR1200','REV4000','TXN-7ABE3263C65F25A5');
INSERT INTO transactions VALUES(43,102,'REV4000','2026-11-09','DOC-0043','INV-4012','C-4002','BR-4002','CUST-08',42603.77999999999884,'AUD','AR1200','REV4000','TXN-4A5A5F5E41997B67');
INSERT INTO transactions VALUES(44,102,'REV4000','2026-04-24','DOC-0044','INV-4013','C-4003','BR-4003','CUST-07',18660.38000000000101,'AUD','AR1200','REV4000','TXN-2927C7E916BAC836');
INSERT INTO transactions VALUES(45,102,'REV4000','2026-01-03','DOC-0045','INV-4014','C-4004','BR-4004','CUST-01',51281.63999999999942,'AUD','AR1200','REV4000','TXN-FB82895DA5FAFAFB');
INSERT INTO transactions VALUES(46,102,'REV4000','2026-09-27','DOC-0046','INV-4015','C-4005','BR-4005','CUST-02',68284.30999999999768,'AUD','AR1200','REV4000','TXN-79DA90DEB3B6DA9D');
INSERT INTO transactions VALUES(47,102,'EXP6000','2026-04-08','DOC-0047','INV-4500','C-450','BR-450','SUP-13',34538.02999999999884,'AUD','EXP6000','CASH1000','TXN-B4515A559E5A4D41');
INSERT INTO transactions VALUES(48,102,'EXP6000','2026-09-09','DOC-0048','INV-4501','C-451','BR-451','SUP-21',9357.09000000000014,'AUD','EXP6000','CASH1000','TXN-C480A6896FCF3BA5');
INSERT INTO transactions VALUES(49,102,'EXP6000','2026-06-22','DOC-0049','INV-4502','C-452','BR-452','SUP-25',38246.86000000000058,'AUD','EXP6000','CASH1000','TXN-5059B91E4A72A58B');
INSERT INTO transactions VALUES(50,102,'EXP6000','2026-03-18','DOC-0050','INV-4503','C-453','BR-453','SUP-17',26541.11000000000058,'AUD','EXP6000','CASH1000','TXN-A9FA43AF64036754');
INSERT INTO transactions VALUES(51,103,'REV4000','2026-03-20','DOC-0051','INV-5000','C-5000','BR-5000','CUST-09',42113.86000000000058,'AUD','AR1200','REV4000','TXN-424A31CE35C8C441');
INSERT INTO transactions VALUES(52,103,'REV4000','2026-07-22','DOC-0052','INV-5001','C-5001','BR-5001','CUST-03',131037.7200000000011,'AUD','AR1200','REV4000','TXN-4959B8B75FFDCACA');
INSERT INTO transactions VALUES(53,103,'REV4000','2026-10-10','DOC-0053','INV-5002','C-5002','BR-5002','CUST-09',58861.40000000000145,'AUD','AR1200','REV4000','TXN-75B37A26805D9213');
INSERT INTO transactions VALUES(54,103,'REV4000','2026-03-17','DOC-0054','INV-5003','C-5003','BR-5003','CUST-04',53888.84999999999855,'AUD','AR1200','REV4000','TXN-6CF2E168B22963B3');
INSERT INTO transactions VALUES(55,103,'REV4000','2026-02-13','DOC-0055','INV-5004','C-5004','BR-5004','CUST-02',9089.799999999999272,'AUD','AR1200','REV4000','TXN-339BB9477F2861B2');
INSERT INTO transactions VALUES(56,104,'REV4000','2026-12-31','DOC-0056','INV-6001','C-900','BR-913','CUST-08',150200.5499999999884,'AUD','AR1200','REV4000','TXN-B7A0AF7FA9429DB2');
INSERT INTO transactions VALUES(57,104,'REV4000','2026-12-29','DOC-0057','INV-6002',NULL,'BR-914','CUST-08',95000.0,'AUD','AR1200','REV4000','TXN-CF1C3961D34EC3AF');
INSERT INTO transactions VALUES(58,101,'REV4000','2026-11-28','DOC-0058','INV-1950','C-1950',NULL,'CUST-06',64350.0,'AUD','AR1200','REV4000','TXN-3D36C7A06A72D68C');
INSERT INTO transactions VALUES(59,101,'AR1200','2026-07-02','DOC-0059','AR-2010','C-2010','BR-2003','CUST-03',18240.59999999999854,'AUD','CASH1000','AR1200','TXN-6E61266E587C9634');
INSERT INTO transactions VALUES(60,102,'REV4000','2026-05-06','DOC-0060','INV-4016','C-4003','BR-4016','CUST-07',22410.90000000000146,'AUD','AR1200','REV4000','TXN-3AB44340C3E3DA07');
INSERT INTO transactions VALUES(61,101,'AR1200','2026-12-30','DOC-0061','INV1902','C-1902','BR-1902','CUST-04',68000.0,'AUD','AR1200','REV4000','TXN-DCA3DA87EED5FB35');
CREATE TABLE samples (
    sample_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, account_code TEXT, transaction_hash TEXT,
    sample_type TEXT, selection_reason TEXT, selected_by TEXT,
    selected_at TEXT, testing_status TEXT, reuse_status TEXT,
    reuse_reason TEXT, assertions_reused TEXT, assertions_to_perform TEXT,
    book_amount REAL, audited_amount REAL
);
INSERT INTO samples VALUES(1,1,101,'REV4000','TXN-D633D5352460F123','Target','red flag score 80 (DUPLICATE_INVOICE)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',79802.53999999999359,NULL);
INSERT INTO samples VALUES(2,1,101,'REV4000','TXN-95429948D500EC5B','Target','amount 180,501 >= TE 126,750','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',180500.75,NULL);
INSERT INTO samples VALUES(3,1,101,'REV4000','TXN-1B03E3A1A259838A','Target','red flag score 76 (ML_ANOMALY); amount 320,180 >= TE 126,750; month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',320180.4000000000232,NULL);
INSERT INTO samples VALUES(4,1,101,'REV4000','TXN-919E5AC49E09D80F','Target','red flag score 90 (DUPLICATE_BANK_REF, DUPLICATE_CONTRACT); round amount (potential fabrication); month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','In progress','-','No prior evidence under other accounts','','Completeness',68000.0,NULL);
INSERT INTO samples VALUES(5,1,101,'REV4000','TXN-36FB2EE0DC899FBC','Target','red flag score 80 (DUPLICATE_INVOICE); amount 250,000 >= TE 126,750; round amount (potential fabrication)','system','2026-12-05 02:44:24','In progress','-','No prior evidence under other accounts','','Completeness',250000.0,NULL);
INSERT INTO samples VALUES(6,1,101,'REV4000','TXN-3D36C7A06A72D68C','Target','red flag score 84 (MISSING_BANK_RECEIPT, ML_ANOMALY); month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',64350.0,NULL);
INSERT INTO samples VALUES(7,1,101,'REV4000','TXN-402BA84ED44D3669','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',39014.12000000000262,NULL);
INSERT INTO samples VALUES(8,1,101,'REV4000','TXN-28DFB249D9034B02','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',61786.2300000000032,NULL);
INSERT INTO samples VALUES(9,1,101,'REV4000','TXN-C1AB6E41152A6F3F','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',65633.85000000000583,NULL);
INSERT INTO samples VALUES(10,1,101,'REV4000','TXN-958CC8273F7752BA','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',4177.060000000000401,NULL);
INSERT INTO samples VALUES(11,1,101,'REV4000','TXN-C8EBC1AB6F95F3BC','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',45864.05000000000292,NULL);
INSERT INTO samples VALUES(12,1,101,'AR1200','TXN-36FB2EE0DC899FBC','Target','red flag score 80 (DUPLICATE_INVOICE); amount 250,000 >= TE 126,750; round amount (potential fabrication)','system','2026-12-05 02:44:24','Not tested','Partially reusable','Accuracy covered by REV4000; perform only Existence, Valuation, Rights','Accuracy','Existence, Valuation, Rights',250000.0,NULL);
INSERT INTO samples VALUES(13,1,101,'AR1200','TXN-2C01EC327CD05FDD','Target','red flag score 85 (DUPLICATE_BANK_REF)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',53379.23999999999797,NULL);
INSERT INTO samples VALUES(14,1,101,'AR1200','TXN-6E61266E587C9634','Target','red flag score 85 (DUPLICATE_BANK_REF)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',18240.59999999999854,NULL);
INSERT INTO samples VALUES(15,1,101,'AR1200','TXN-DCA3DA87EED5FB35','Target','red flag score 90 (DUPLICATE_BANK_REF, DUPLICATE_CONTRACT); round amount (potential fabrication); month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',68000.0,NULL);
INSERT INTO samples VALUES(16,1,101,'AR1200','TXN-82B9D2AA26D2FF84','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',55130.15000000000145,NULL);
INSERT INTO samples VALUES(17,1,101,'AR1200','TXN-32008B1279D50BB5','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',46300.83999999999651,NULL);
INSERT INTO samples VALUES(18,1,101,'AR1200','TXN-36EEEF45CF125BD6','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',28997.36000000000058,NULL);
INSERT INTO samples VALUES(19,1,101,'AR1200','TXN-B6615278E732F9D9','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',38160.22000000000116,NULL);
INSERT INTO samples VALUES(20,1,101,'AR1200','TXN-266DB915308EC991','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Existence, Accuracy, Valuation, Rights',31507.54000000000087,NULL);
INSERT INTO samples VALUES(21,1,101,'EXP6000','TXN-88F097EBC895191A','Target','red flag score 80 (DUPLICATE_INVOICE)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',32351.86000000000058,NULL);
INSERT INTO samples VALUES(22,1,101,'EXP6000','TXN-80F757EBB852D77D','Target','round amount (potential fabrication)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',15000.0,NULL);
INSERT INTO samples VALUES(23,1,101,'EXP6000','TXN-9A5351D4E7B4E6E6','Target','round amount (potential fabrication)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',15000.0,NULL);
INSERT INTO samples VALUES(24,1,101,'EXP6000','TXN-01EFD2501941390B','Target','round amount (potential fabrication)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',15000.0,NULL);
INSERT INTO samples VALUES(25,1,101,'EXP6000','TXN-F5AE824FA90405FD','Target','red flag score 80 (DUPLICATE_INVOICE); round amount (potential fabrication)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',42000.0,NULL);
INSERT INTO samples VALUES(26,1,101,'EXP6000','TXN-F0DD066B2B2B29B7','Target','red flag score 100 (MISSING_CONTRACT, ML_ANOMALY); amount 800,000 >= TE 126,750; round amount (potential fabrication)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',800000.0,NULL);
INSERT INTO samples VALUES(27,1,101,'EXP6000','TXN-C7AD86F3B7636ECA','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',28809.3100000000013,NULL);
INSERT INTO samples VALUES(28,1,101,'EXP6000','TXN-C4F32ED7E465DFBF','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',12339.46999999999935,NULL);
INSERT INTO samples VALUES(29,1,101,'EXP6000','TXN-2F5E4C1688B8D894','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',14909.48999999999979,NULL);
INSERT INTO samples VALUES(30,1,101,'EXP6000','TXN-8877540111CA3848','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',22667.25,NULL);
INSERT INTO samples VALUES(31,1,101,'EXP6000','TXN-B2D8E629A2915594','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',6673.869999999999891,NULL);
INSERT INTO samples VALUES(32,1,102,'REV4000','TXN-167168CA863CAEC2','Target','amount 900,300 >= TE 126,750; month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','Tested','-','No prior evidence under other accounts','','',900300.0999999999768,NULL);
INSERT INTO samples VALUES(33,1,102,'REV4000','TXN-F67E332E75BC11C3','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',30694.93000000000029,NULL);
INSERT INTO samples VALUES(34,1,102,'REV4000','TXN-4A5A5F5E41997B67','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',42603.77999999999884,NULL);
INSERT INTO samples VALUES(35,1,102,'REV4000','TXN-FB82895DA5FAFAFB','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',51281.63999999999942,NULL);
INSERT INTO samples VALUES(36,1,102,'REV4000','TXN-3AB44340C3E3DA07','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',22410.90000000000146,NULL);
INSERT INTO samples VALUES(37,1,102,'REV4000','TXN-2927C7E916BAC836','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',18660.38000000000101,NULL);
INSERT INTO samples VALUES(38,1,102,'AR1200','TXN-167168CA863CAEC2','Target','amount 900,300 >= TE 126,750; month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','Not tested','Reusable','All required assertions (Existence, Accuracy, Valuation, Rights) already tested under REV4000; reuse evidence','Existence, Accuracy, Valuation, Rights','',900300.0999999999768,NULL);
INSERT INTO samples VALUES(39,1,102,'EXP6000','TXN-B4515A559E5A4D41','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',34538.02999999999884,NULL);
INSERT INTO samples VALUES(40,1,102,'EXP6000','TXN-C480A6896FCF3BA5','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',9357.09000000000014,NULL);
INSERT INTO samples VALUES(41,1,102,'EXP6000','TXN-A9FA43AF64036754','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',26541.11000000000058,NULL);
INSERT INTO samples VALUES(42,1,102,'EXP6000','TXN-5059B91E4A72A58B','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Accuracy, Cutoff',38246.86000000000058,NULL);
INSERT INTO samples VALUES(43,1,103,'REV4000','TXN-4959B8B75FFDCACA','Target','amount 131,038 >= TE 126,750','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',131037.7200000000011,NULL);
INSERT INTO samples VALUES(44,1,103,'REV4000','TXN-424A31CE35C8C441','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',42113.86000000000058,NULL);
INSERT INTO samples VALUES(45,1,103,'REV4000','TXN-75B37A26805D9213','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',58861.40000000000145,NULL);
INSERT INTO samples VALUES(46,1,103,'REV4000','TXN-339BB9477F2861B2','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',9089.799999999999272,NULL);
INSERT INTO samples VALUES(47,1,103,'REV4000','TXN-6CF2E168B22963B3','NSS','random non-statistical sample','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',53888.84999999999855,NULL);
INSERT INTO samples VALUES(48,1,104,'REV4000','TXN-B7A0AF7FA9429DB2','Target','amount 150,201 >= TE 126,750; month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',150200.5499999999884,NULL);
INSERT INTO samples VALUES(49,1,104,'REV4000','TXN-CF1C3961D34EC3AF','Target','red flag score 70 (MISSING_CONTRACT); round amount (potential fabrication); month/year-end posting (cut-off risk)','system','2026-12-05 02:44:24','Not tested','-','No prior evidence under other accounts','','Occurrence, Completeness, Accuracy, Cutoff',95000.0,NULL);
CREATE TABLE mus_plans (
    engagement_id INTEGER, entity_id INTEGER, account_code TEXT,
    book_value REAL, sample_size INTEGER, interval REAL, confidence INTEGER,
    expected_misstatement REAL, random_start REAL, items_selected INTEGER,
    te REAL, PRIMARY KEY (engagement_id, entity_id, account_code)
);
CREATE TABLE anomaly_scores (
    engagement_id INTEGER, transaction_hash TEXT, entity_id INTEGER,
    account_code TEXT, document_number TEXT, counterparty_id TEXT,
    transaction_date TEXT, amount REAL, anomaly_score REAL, rank INTEGER,
    flagged INTEGER, factors TEXT, model TEXT,
    scored_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (engagement_id, transaction_hash)
);
INSERT INTO anomaly_scores VALUES(1,'TXN-F0DD066B2B2B29B7',101,'EXP6000','DOC-0038','SUP-12','2026-04-18',800000.0,100.0,1,1,'41.9x the median amount on EXP6000 at entity 101; missing contract number; amount 800,000 vs population median 42,000','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-3D36C7A06A72D68C',101,'REV4000','DOC-0058','CUST-06','2026-11-28',64350.0,78.90000000000000569,2,1,'missing bank reference; 3.9x CUST-06''s usual amount; posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-1B03E3A1A259838A',101,'REV4000','DOC-0016','CUST-03','2026-12-31',320180.4000000000232,76.40000000000000569,3,1,'4.2x CUST-03''s usual amount; amount 320,180 vs population median 42,000; 5.0x the median amount on REV4000 at entity 101','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-167168CA863CAEC2',102,'REV4000','DOC-0039','CUST-05','2026-11-30',900300.0999999999768,75.29999999999999716,4,0,'amount 900,300 vs population median 42,000; 19.3x the median amount on REV4000 at entity 102','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-36FB2EE0DC899FBC',101,'REV4000','DOC-0018','CUST-01','2026-03-15',250000.0,73.20000000000000284,5,0,'round amount (250,000); amount 250,000 vs population median 42,000; posted on a Sunday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-CF1C3961D34EC3AF',104,'REV4000','DOC-0057','CUST-08','2026-12-29',95000.0,72.09999999999999431,6,0,'missing contract number; round amount (95,000)','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-95429948D500EC5B',101,'REV4000','DOC-0015','CUST-02','2026-06-20',180500.75,69.59999999999999431,7,0,'3.1x CUST-02''s usual amount; posted on a Saturday; amount 180,501 vs population median 42,000','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-F5AE824FA90405FD',101,'EXP6000','DOC-0037','SUP-11','2026-08-01',42000.0,64.0,8,0,'2.5x SUP-11''s usual amount; round amount (42,000); posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-7ABE3263C65F25A5',102,'REV4000','DOC-0042','CUST-08','2026-03-14',103594.7400000000052,46.89999999999999858,9,0,'posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-DCA3DA87EED5FB35',101,'AR1200','DOC-0061','CUST-04','2026-12-30',68000.0,43.5,10,0,'round amount (68,000)','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-919E5AC49E09D80F',101,'REV4000','DOC-0017','CUST-04','2026-12-31',68000.0,38.79999999999999715,11,0,'round amount (68,000)','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-63BE1120F86A1B9F',101,'REV4000','DOC-0006','CUST-08','2026-08-01',73875.0,37.89999999999999858,12,0,'posted on a Saturday; 1.9x CUST-08''s usual amount','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-4959B8B75FFDCACA',103,'REV4000','DOC-0052','CUST-03','2026-07-22',131037.7200000000011,37.60000000000000142,13,0,'amount 131,038 vs population median 42,000','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-C8EBC1AB6F95F3BC',101,'REV4000','DOC-0014','CUST-09','2026-02-14',45864.05000000000292,37.5,14,0,'posted on a Saturday; counterparty CUST-09 appears 5 times at this entity','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-FB82895DA5FAFAFB',102,'REV4000','DOC-0045','CUST-01','2026-01-03',51281.63999999999942,37.0,15,0,'posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-D633D5352460F123',101,'REV4000','DOC-0002','CUST-09','2026-10-20',79802.53999999999359,36.39999999999999858,16,0,'counterparty CUST-09 appears 5 times at this entity','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-C7AD86F3B7636ECA',101,'EXP6000','DOC-0026','SUP-25','2026-08-22',28809.3100000000013,33.5,17,0,'posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-28DFB249D9034B02',101,'REV4000','DOC-0007','CUST-05','2026-04-13',61786.2300000000032,33.39999999999999858,18,0,'2.2x CUST-05''s usual amount','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-B7A0AF7FA9429DB2',104,'REV4000','DOC-0056','CUST-08','2026-12-31',150200.5499999999884,33.10000000000000142,19,0,'amount 150,201 vs population median 42,000','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-79DA90DEB3B6DA9D',102,'REV4000','DOC-0046','CUST-02','2026-09-27',68284.30999999999768,32.79999999999999715,20,0,'posted on a Sunday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-C1AB6E41152A6F3F',101,'REV4000','DOC-0010','CUST-09','2026-02-18',65633.85000000000583,32.10000000000000142,21,0,'counterparty CUST-09 appears 5 times at this entity','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-2C01EC327CD05FDD',101,'AR1200','DOC-0023','CUST-09','2026-01-23',53379.23999999999797,30.60000000000000142,22,0,'counterparty CUST-09 appears 5 times at this entity','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-80F757EBB852D77D',101,'EXP6000','DOC-0034','SUP-09','2026-01-27',15000.0,29.69999999999999929,23,0,'round amount (15,000)','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-88F097EBC895191A',101,'EXP6000','DOC-0028','SUP-25','2026-05-18',32351.86000000000058,28.30000000000000071,24,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-8F8C8F7347034A61',101,'REV4000','DOC-0009','CUST-02','2026-09-21',89969.74000000000524,27.0,25,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-82B9D2AA26D2FF84',101,'AR1200','DOC-0020','CUST-07','2026-10-16',55130.15000000000145,26.10000000000000142,26,0,'1.7x CUST-07''s usual amount','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-F67E332E75BC11C3',102,'REV4000','DOC-0041','CUST-09','2026-02-15',30694.93000000000029,25.60000000000000142,27,0,'posted on a Sunday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-75B37A26805D9213',103,'REV4000','DOC-0053','CUST-09','2026-10-10',58861.40000000000145,25.0,28,0,'posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-958CC8273F7752BA',101,'REV4000','DOC-0012','CUST-06','2026-12-12',4177.060000000000401,24.5,29,0,'posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-01EFD2501941390B',101,'EXP6000','DOC-0036','SUP-09','2026-08-26',15000.0,23.60000000000000142,30,0,'round amount (15,000)','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-9A5351D4E7B4E6E6',101,'EXP6000','DOC-0035','SUP-09','2026-05-11',15000.0,22.39999999999999857,31,0,'round amount (15,000)','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-B6615278E732F9D9',101,'AR1200','DOC-0025','CUST-02','2026-08-08',38160.22000000000116,20.60000000000000143,32,0,'posted on a Saturday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-402BA84ED44D3669',101,'REV4000','DOC-0003','CUST-08','2026-10-18',39014.12000000000262,19.89999999999999857,33,0,'posted on a Sunday','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-9D285ABFB01B5348',101,'REV4000','DOC-0013','CUST-09','2026-02-13',42574.37999999999738,18.19999999999999929,34,0,'counterparty CUST-09 appears 5 times at this entity','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-32008B1279D50BB5',101,'AR1200','DOC-0022','CUST-04','2026-01-19',46300.83999999999651,15.90000000000000035,35,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-E65E29B22F62D56A',101,'REV4000','DOC-0004','CUST-04','2026-10-15',68090.27999999999884,14.40000000000000035,36,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-059D0AA58D03002B',101,'EXP6000','DOC-0027','SUP-22','2026-09-09',27054.34999999999855,12.90000000000000035,37,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-6CF2E168B22963B3',103,'REV4000','DOC-0054','CUST-04','2026-03-17',53888.84999999999855,12.30000000000000071,38,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-B4515A559E5A4D41',102,'EXP6000','DOC-0047','SUP-13','2026-04-08',34538.02999999999884,8.5,39,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-4A5A5F5E41997B67',102,'REV4000','DOC-0043','CUST-08','2026-11-09',42603.77999999999884,8.400000000000000355,40,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-8877540111CA3848',101,'EXP6000','DOC-0033','SUP-23','2026-08-26',22667.25,8.199999999999999289,41,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-5059B91E4A72A58B',102,'EXP6000','DOC-0049','SUP-25','2026-06-22',38246.86000000000058,8.199999999999999289,42,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-339BB9477F2861B2',103,'REV4000','DOC-0055','CUST-02','2026-02-13',9089.799999999999272,7.900000000000000355,43,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-3AB44340C3E3DA07',102,'REV4000','DOC-0060','CUST-07','2026-05-06',22410.90000000000146,7.700000000000000177,44,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-C480A6896FCF3BA5',102,'EXP6000','DOC-0048','SUP-21','2026-09-09',9357.09000000000014,6.200000000000000177,45,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-2F5E4C1688B8D894',101,'EXP6000','DOC-0031','SUP-25','2026-10-15',14909.48999999999979,5.900000000000000355,46,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-90EC76010203A0FC',101,'REV4000','DOC-0005','CUST-05','2026-02-04',2223.070000000000164,5.299999999999999823,47,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-A9FA43AF64036754',102,'EXP6000','DOC-0050','SUP-17','2026-03-18',26541.11000000000058,4.799999999999999823,48,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-A4D671AD967731B5',101,'REV4000','DOC-0001','CUST-02','2026-09-17',12482.54999999999928,4.200000000000000177,49,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-C4F32ED7E465DFBF',101,'EXP6000','DOC-0029','SUP-16','2026-07-14',12339.46999999999935,3.899999999999999912,50,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-8953303E4A0004B1',101,'EXP6000','DOC-0032','SUP-25','2026-04-09',19092.91999999999825,3.700000000000000177,51,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-36EEEF45CF125BD6',101,'AR1200','DOC-0024','CUST-07','2026-02-23',28997.36000000000058,3.0,52,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-424A31CE35C8C441',103,'REV4000','DOC-0051','CUST-09','2026-03-20',42113.86000000000058,2.600000000000000088,53,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-FF26C67B195A5575',101,'REV4000','DOC-0011','CUST-05','2026-08-05',27706.72000000000116,1.0,54,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-2927C7E916BAC836',102,'REV4000','DOC-0044','CUST-07','2026-04-24',18660.38000000000101,0.5,55,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-B2D8E629A2915594',101,'EXP6000','DOC-0030','SUP-11','2026-05-01',6673.869999999999891,0.4000000000000000222,56,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-6E61266E587C9634',101,'AR1200','DOC-0059','CUST-03','2026-07-02',18240.59999999999854,0.4000000000000000222,57,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-212A7D266AEB09AE',101,'REV4000','DOC-0008','CUST-07','2026-06-26',32593.88999999999942,0.2999999999999999889,58,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
INSERT INTO anomaly_scores VALUES(1,'TXN-266DB915308EC991',101,'AR1200','DOC-0021','CUST-08','2026-05-14',31507.54000000000087,0.0,59,0,'unusual combination of otherwise ordinary features','IsolationForest n_estimators=300 seed=2026 top_share=0.05','2026-12-05 02:44:24');
CREATE TABLE evidence_tests (
    test_id INTEGER PRIMARY KEY AUTOINCREMENT, transaction_hash TEXT,
    tested_account TEXT, assertion TEXT, evidence_type TEXT,
    evidence_reference TEXT, test_result TEXT, prepared_by TEXT,
    reviewed_by TEXT, test_date TEXT
);
INSERT INTO evidence_tests VALUES(1,'TXN-36FB2EE0DC899FBC','REV4000','Occurrence','Invoice + delivery note','WP-R-101-01','Pass','J. Auditor','S. Manager','2026-11-05');
INSERT INTO evidence_tests VALUES(2,'TXN-36FB2EE0DC899FBC','REV4000','Accuracy','Invoice + contract price','WP-R-101-01','Pass','J. Auditor','S. Manager','2026-11-05');
INSERT INTO evidence_tests VALUES(3,'TXN-36FB2EE0DC899FBC','REV4000','Cutoff','Delivery note date','WP-R-101-01','Pass','J. Auditor','S. Manager','2026-11-05');
INSERT INTO evidence_tests VALUES(4,'TXN-167168CA863CAEC2','REV4000','Occurrence','Invoice + signed delivery','WP-R-102-04','Pass','J. Auditor','S. Manager','2026-11-12');
INSERT INTO evidence_tests VALUES(5,'TXN-167168CA863CAEC2','REV4000','Accuracy','Invoice + contract price','WP-R-102-04','Pass','J. Auditor','S. Manager','2026-11-12');
INSERT INTO evidence_tests VALUES(6,'TXN-167168CA863CAEC2','REV4000','Cutoff','Delivery note date','WP-R-102-04','Pass','J. Auditor','S. Manager','2026-11-12');
INSERT INTO evidence_tests VALUES(7,'TXN-167168CA863CAEC2','REV4000','Completeness','Contract-to-invoice trace','WP-R-102-04','Pass','J. Auditor','S. Manager','2026-11-12');
INSERT INTO evidence_tests VALUES(8,'TXN-167168CA863CAEC2','REV4000','Existence','Customer confirmation','WP-R-102-05','Pass','J. Auditor','S. Manager','2026-11-13');
INSERT INTO evidence_tests VALUES(9,'TXN-167168CA863CAEC2','REV4000','Valuation','Subsequent bank receipt','WP-R-102-05','Pass','J. Auditor','S. Manager','2026-11-13');
INSERT INTO evidence_tests VALUES(10,'TXN-167168CA863CAEC2','REV4000','Rights','Customer confirmation','WP-R-102-05','Pass','J. Auditor','S. Manager','2026-11-13');
INSERT INTO evidence_tests VALUES(11,'TXN-919E5AC49E09D80F','REV4000','Occurrence','Invoice + delivery note','WP-R-101-07','Pass','J. Auditor','S. Manager','2026-11-20');
INSERT INTO evidence_tests VALUES(12,'TXN-919E5AC49E09D80F','REV4000','Accuracy','Invoice + contract price','WP-R-101-07','Pass','J. Auditor','S. Manager','2026-11-20');
INSERT INTO evidence_tests VALUES(13,'TXN-919E5AC49E09D80F','REV4000','Cutoff','Delivery note date','WP-R-101-07','Pass','J. Auditor','S. Manager','2026-11-20');
CREATE TABLE assertion_requirements (
    req_id INTEGER PRIMARY KEY AUTOINCREMENT, account_type TEXT,
    assertion TEXT, is_required INTEGER DEFAULT 1
);
INSERT INTO assertion_requirements VALUES(1,'Revenue','Occurrence',1);
INSERT INTO assertion_requirements VALUES(2,'Revenue','Accuracy',1);
INSERT INTO assertion_requirements VALUES(3,'Revenue','Cutoff',1);
INSERT INTO assertion_requirements VALUES(4,'Revenue','Completeness',1);
INSERT INTO assertion_requirements VALUES(5,'Asset','Existence',1);
INSERT INTO assertion_requirements VALUES(6,'Asset','Valuation',1);
INSERT INTO assertion_requirements VALUES(7,'Asset','Accuracy',1);
INSERT INTO assertion_requirements VALUES(8,'Asset','Rights',1);
INSERT INTO assertion_requirements VALUES(9,'Expense','Occurrence',1);
INSERT INTO assertion_requirements VALUES(10,'Expense','Accuracy',1);
INSERT INTO assertion_requirements VALUES(11,'Expense','Cutoff',1);
INSERT INTO assertion_requirements VALUES(12,'Liability','Completeness',1);
INSERT INTO assertion_requirements VALUES(13,'Liability','Valuation',1);
INSERT INTO assertion_requirements VALUES(14,'Liability','Rights',1);
CREATE TABLE alerts (
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, alert_key TEXT, transaction_hash TEXT, alert_type TEXT,
    severity TEXT, alert_score REAL, description TEXT, recommended_action TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
INSERT INTO alerts VALUES(1,1,101,'ALR-8D99C882619C','TXN-F0DD066B2B2B29B7','ML_ANOMALY','High',100.0,'DOC-0038 ranked #1 of 59 by the model (anomaly score 100): 41.9x the median amount on EXP6000 at entity 101; missing contract number; amount 800,000 vs population median 42,000','Find out why the transaction is unusual: vouch to source documents, confirm the business rationale and approval; clear with a note if explained','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(2,1,104,'ALR-FB7E22F90DB6',NULL,'PERIOD_END_CONCENTRATION','High',90.0,'Entity 104: 100% of revenue (245,201 of 245,201, 2 txns) posted in the last 7 days of the year','Extend cut-off testing around year end; inspect delivery dates and post-year-end credit notes','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(3,1,101,'ALR-2C17C80158E6','TXN-2C01EC327CD05FDD','DUPLICATE_BANK_REF','High',85.0,'Bank reference BR-2003 also used by DOC-0059 (CUST-03, 18,240.60); different counterparties','Trace the bank reference to the bank statement; one receipt cannot settle two unrelated transactions','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(4,1,101,'ALR-B334B4C2CB1A','TXN-6E61266E587C9634','DUPLICATE_BANK_REF','High',85.0,'Bank reference BR-2003 also used by DOC-0023 (CUST-09, 53,379.24); different counterparties','Trace the bank reference to the bank statement; one receipt cannot settle two unrelated transactions','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(5,1,101,'ALR-33E88549871A','TXN-919E5AC49E09D80F','DUPLICATE_BANK_REF','High',85.0,'Bank reference BR-1902 also used by DOC-0061 (CUST-04, 68,000.00); same counterparty','Trace the bank reference to the bank statement; one receipt cannot settle two unrelated transactions','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(6,1,101,'ALR-E365E06B5B5B','TXN-DCA3DA87EED5FB35','DUPLICATE_BANK_REF','High',85.0,'Bank reference BR-1902 also used by DOC-0017 (CUST-04, 68,000.00); same counterparty','Trace the bank reference to the bank statement; one receipt cannot settle two unrelated transactions','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(7,1,104,'ALR-E5417EE31AFB',NULL,'COUNTERPARTY_CONCENTRATION','High',80.0,'Entity 104: customer CUST-08 is 100% of revenue (245,201 of 245,201)','Assess dependency and related-party risk; consider confirmation of the balance','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(8,1,101,'ALR-31C5A70B54EB','TXN-36FB2EE0DC899FBC','DUPLICATE_INVOICE','High',80.0,'Invoice INV-1001 also used by DOC-0002 (CUST-09, 79,802.54); different counterparties','Vouch both postings to the original invoice; confirm this is not a duplicate payment / duplicate billing','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(9,1,101,'ALR-146AB0E906BC','TXN-88F097EBC895191A','DUPLICATE_INVOICE','High',80.0,'Invoice INV-3002 also used by DOC-0037 (SUP-11, 42,000.00); different counterparties','Vouch both postings to the original invoice; confirm this is not a duplicate payment / duplicate billing','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(10,1,101,'ALR-5EF80A67FB84','TXN-D633D5352460F123','DUPLICATE_INVOICE','High',80.0,'Invoice INV-1001 also used by DOC-0018 (CUST-01, 250,000.00); different counterparties','Vouch both postings to the original invoice; confirm this is not a duplicate payment / duplicate billing','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(11,1,101,'ALR-37D2B6D9AB05','TXN-F5AE824FA90405FD','DUPLICATE_INVOICE','High',80.0,'Invoice INV-3002 also used by DOC-0028 (SUP-25, 32,351.86); different counterparties','Vouch both postings to the original invoice; confirm this is not a duplicate payment / duplicate billing','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(12,1,101,'ALR-C191248E8FE3','TXN-3D36C7A06A72D68C','ML_ANOMALY','High',78.90000000000000569,'DOC-0058 ranked #2 of 59 by the model (anomaly score 79): missing bank reference; 3.9x CUST-06''s usual amount; posted on a Saturday','Find out why the transaction is unusual: vouch to source documents, confirm the business rationale and approval; clear with a note if explained','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(13,1,101,'ALR-37386389A74D','TXN-1B03E3A1A259838A','ML_ANOMALY','High',76.40000000000000569,'DOC-0016 ranked #3 of 59 by the model (anomaly score 76): 4.2x CUST-03''s usual amount; amount 320,180 vs population median 42,000; 5.0x the median amount on REV4000 at entity 101','Find out why the transaction is unusual: vouch to source documents, confirm the business rationale and approval; clear with a note if explained','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(14,1,101,'ALR-DC86F4021938','TXN-3D36C7A06A72D68C','MISSING_BANK_RECEIPT','High',75.0,'DOC-0058: revenue of 64,350.00 with no matching bank reference','Obtain evidence of cash receipt or subsequent settlement; assess occurrence of revenue','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(15,1,104,'ALR-B4737EC472E0','TXN-CF1C3961D34EC3AF','MISSING_CONTRACT','High',70.0,'DOC-0057: amount 95,000.00 >= 50,000 with no contract number','Obtain the contract or approval; assess authorisation and existence of the commitment','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(16,1,101,'ALR-C8983E1F4887','TXN-F0DD066B2B2B29B7','MISSING_CONTRACT','High',70.0,'DOC-0038: amount 800,000.00 >= 50,000 with no contract number','Obtain the contract or approval; assess authorisation and existence of the commitment','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(17,1,101,'ALR-29FA95837FAB',NULL,'COUNTERPARTY_CONCENTRATION','Medium',68.06266660267063174,'Entity 101: supplier SUP-12 is 76% of expense (800,000 of 1,050,899)','Assess dependency and related-party risk; consider confirmation of the balance','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(18,1,102,'ALR-608A36300B0D',NULL,'COUNTERPARTY_CONCENTRATION','Medium',66.36604108358010023,'Entity 102: customer CUST-05 is 73% of revenue (900,300 of 1,237,831)','Assess dependency and related-party risk; consider confirmation of the balance','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(19,1,101,'ALR-430E653F88CC','TXN-01EFD2501941390B','SAME_AMOUNT_FREQUENCY','Medium',65.0,'SUP-09 has 3 transactions of exactly 15,000.00','Inspect the underlying invoices and services; check for split purchases or fictitious billing','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(20,1,101,'ALR-4EEE0ADE208F','TXN-80F757EBB852D77D','SAME_AMOUNT_FREQUENCY','Medium',65.0,'SUP-09 has 3 transactions of exactly 15,000.00','Inspect the underlying invoices and services; check for split purchases or fictitious billing','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(21,1,101,'ALR-3FFEDA5C8608','TXN-9A5351D4E7B4E6E6','SAME_AMOUNT_FREQUENCY','Medium',65.0,'SUP-09 has 3 transactions of exactly 15,000.00','Inspect the underlying invoices and services; check for split purchases or fictitious billing','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(22,1,102,'ALR-C28CE4D57A4D','TXN-2927C7E916BAC836','DUPLICATE_CONTRACT','Medium',55.0,'Contract C-4003 also used by DOC-0060 (CUST-07, 22,410.90); same counterparty','Inspect the contract; confirm both transactions are genuinely separate deliveries under it','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(23,1,102,'ALR-33E40C2E9AA8','TXN-3AB44340C3E3DA07','DUPLICATE_CONTRACT','Medium',55.0,'Contract C-4003 also used by DOC-0044 (CUST-07, 18,660.38); same counterparty','Inspect the contract; confirm both transactions are genuinely separate deliveries under it','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(24,1,101,'ALR-1D1D9C485223','TXN-919E5AC49E09D80F','DUPLICATE_CONTRACT','Medium',55.0,'Contract C-1902 also used by DOC-0061 (CUST-04, 68,000.00); same counterparty','Inspect the contract; confirm both transactions are genuinely separate deliveries under it','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(25,1,101,'ALR-406A6330CE26','TXN-DCA3DA87EED5FB35','DUPLICATE_CONTRACT','Medium',55.0,'Contract C-1902 also used by DOC-0017 (CUST-04, 68,000.00); same counterparty','Inspect the contract; confirm both transactions are genuinely separate deliveries under it','2026-12-05 02:44:24');
INSERT INTO alerts VALUES(26,1,103,'ALR-800EAF033E2A',NULL,'COUNTERPARTY_CONCENTRATION','Medium',52.21041322426673759,'Entity 103: customer CUST-03 is 44% of revenue (131,038 of 294,992)','Assess dependency and related-party risk; consider confirmation of the balance','2026-12-05 02:44:24');
CREATE TABLE alert_reviews (
    engagement_id INTEGER, alert_key TEXT, status TEXT, note TEXT,
    reviewed_by TEXT, reviewed_at TEXT,
    PRIMARY KEY (engagement_id, alert_key)
);
CREATE TABLE transaction_links (
    engagement_id INTEGER, hash_a TEXT, hash_b TEXT, score REAL, kind TEXT,
    reason TEXT, status TEXT, note TEXT, decided_by TEXT, decided_at TEXT,
    PRIMARY KEY (engagement_id, hash_a, hash_b)
);
CREATE TABLE sampling_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    run_at TEXT DEFAULT (datetime('now')), run_by TEXT, method TEXT,
    params TEXT, materiality_version_id INTEGER, te REAL,
    n_samples INTEGER, n_target INTEGER, n_other INTEGER, note TEXT
);
INSERT INTO sampling_runs VALUES(1,1,'2026-12-05 02:44:24','system','Target + NSS','{"nss_sample_size": 5, "red_flag_threshold": 70.0, "te": 126750.0}',2,126750.0,49,21,28,NULL);
CREATE TABLE sample_history (
    run_id INTEGER, entity_id INTEGER, account_code TEXT, transaction_hash TEXT,
    sample_type TEXT, selection_reason TEXT, testing_status TEXT, reuse_status TEXT
);
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-D633D5352460F123','Target','red flag score 80 (DUPLICATE_INVOICE)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-95429948D500EC5B','Target','amount 180,501 >= TE 126,750','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-1B03E3A1A259838A','Target','red flag score 76 (ML_ANOMALY); amount 320,180 >= TE 126,750; month/year-end posting (cut-off risk)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-919E5AC49E09D80F','Target','red flag score 90 (DUPLICATE_BANK_REF, DUPLICATE_CONTRACT); round amount (potential fabrication); month/year-end posting (cut-off risk)','In progress','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-36FB2EE0DC899FBC','Target','red flag score 80 (DUPLICATE_INVOICE); amount 250,000 >= TE 126,750; round amount (potential fabrication)','In progress','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-3D36C7A06A72D68C','Target','red flag score 84 (MISSING_BANK_RECEIPT, ML_ANOMALY); month/year-end posting (cut-off risk)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-402BA84ED44D3669','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-28DFB249D9034B02','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-C1AB6E41152A6F3F','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-958CC8273F7752BA','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'REV4000','TXN-C8EBC1AB6F95F3BC','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-36FB2EE0DC899FBC','Target','red flag score 80 (DUPLICATE_INVOICE); amount 250,000 >= TE 126,750; round amount (potential fabrication)','Not tested','Partially reusable');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-2C01EC327CD05FDD','Target','red flag score 85 (DUPLICATE_BANK_REF)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-6E61266E587C9634','Target','red flag score 85 (DUPLICATE_BANK_REF)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-DCA3DA87EED5FB35','Target','red flag score 90 (DUPLICATE_BANK_REF, DUPLICATE_CONTRACT); round amount (potential fabrication); month/year-end posting (cut-off risk)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-82B9D2AA26D2FF84','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-32008B1279D50BB5','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-36EEEF45CF125BD6','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-B6615278E732F9D9','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'AR1200','TXN-266DB915308EC991','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-88F097EBC895191A','Target','red flag score 80 (DUPLICATE_INVOICE)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-80F757EBB852D77D','Target','round amount (potential fabrication)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-9A5351D4E7B4E6E6','Target','round amount (potential fabrication)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-01EFD2501941390B','Target','round amount (potential fabrication)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-F5AE824FA90405FD','Target','red flag score 80 (DUPLICATE_INVOICE); round amount (potential fabrication)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-F0DD066B2B2B29B7','Target','red flag score 100 (MISSING_CONTRACT, ML_ANOMALY); amount 800,000 >= TE 126,750; round amount (potential fabrication)','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-C7AD86F3B7636ECA','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-C4F32ED7E465DFBF','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-2F5E4C1688B8D894','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-8877540111CA3848','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,101,'EXP6000','TXN-B2D8E629A2915594','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'REV4000','TXN-167168CA863CAEC2','Target','amount 900,300 >= TE 126,750; month/year-end posting (cut-off risk)','Tested','-');
INSERT INTO sample_history VALUES(1,102,'REV4000','TXN-F67E332E75BC11C3','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'REV4000','TXN-4A5A5F5E41997B67','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'REV4000','TXN-FB82895DA5FAFAFB','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'REV4000','TXN-3AB44340C3E3DA07','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'REV4000','TXN-2927C7E916BAC836','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'AR1200','TXN-167168CA863CAEC2','Target','amount 900,300 >= TE 126,750; month/year-end posting (cut-off risk)','Not tested','Reusable');
INSERT INTO sample_history VALUES(1,102,'EXP6000','TXN-B4515A559E5A4D41','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'EXP6000','TXN-C480A6896FCF3BA5','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'EXP6000','TXN-A9FA43AF64036754','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,102,'EXP6000','TXN-5059B91E4A72A58B','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,103,'REV4000','TXN-4959B8B75FFDCACA','Target','amount 131,038 >= TE 126,750','Not tested','-');
INSERT INTO sample_history VALUES(1,103,'REV4000','TXN-424A31CE35C8C441','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,103,'REV4000','TXN-75B37A26805D9213','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,103,'REV4000','TXN-339BB9477F2861B2','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,103,'REV4000','TXN-6CF2E168B22963B3','NSS','random non-statistical sample','Not tested','-');
INSERT INTO sample_history VALUES(1,104,'REV4000','TXN-B7A0AF7FA9429DB2','Target','amount 150,201 >= TE 126,750; month/year-end posting (cut-off risk)','Not tested','-');
INSERT INTO sample_history VALUES(1,104,'REV4000','TXN-CF1C3961D34EC3AF','Target','red flag score 70 (MISSING_CONTRACT); round amount (potential fabrication); month/year-end posting (cut-off risk)','Not tested','-');
CREATE TABLE audit_adjustments (
    adjustment_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, account_code TEXT, account_type TEXT, amount REAL,
    description TEXT, posted_by TEXT, posted_at TEXT DEFAULT (datetime('now')),
    applied_in_version INTEGER
);
CREATE TABLE review_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    object_type TEXT, object_key TEXT, from_status TEXT, to_status TEXT,
    note TEXT, changed_by TEXT, changed_at TEXT DEFAULT (datetime('now'))
);
DELETE FROM sqlite_sequence;
INSERT INTO sqlite_sequence VALUES('assertion_requirements',14);
INSERT INTO sqlite_sequence VALUES('evidence_tests',13);
INSERT INTO sqlite_sequence VALUES('materiality_versions',2);
INSERT INTO sqlite_sequence VALUES('scoping_runs',1);
INSERT INTO sqlite_sequence VALUES('alerts',26);
INSERT INTO sqlite_sequence VALUES('samples',49);
INSERT INTO sqlite_sequence VALUES('sampling_runs',1);
COMMIT;
