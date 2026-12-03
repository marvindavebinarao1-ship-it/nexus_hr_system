CREATE DATABASE IF NOT EXISTS hr_management;
USE hr_management;

-- 1. Core Employees Table
CREATE TABLE IF NOT EXISTS employees (
    id INT AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(20) UNIQUE NOT NULL,
    name VARCHAR(150) NOT NULL,
    dept VARCHAR(50) NOT NULL,
    role VARCHAR(100) NOT NULL,
    salary DECIMAL(10, 2) NOT NULL,
    status VARCHAR(20) DEFAULT 'ACTIVE',
    username VARCHAR(150) UNIQUE,
    password_hash VARCHAR(255) DEFAULT 'matrix2026',
    user_role VARCHAR(50) DEFAULT 'EMPLOYEE',
    photo_url VARCHAR(255) DEFAULT 'https://api.dicebear.com/7.x/bottts/svg?seed=nexus'
);

-- 2. System Audit Log Table
CREATE TABLE IF NOT EXISTS audit_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(150) NOT NULL,
    action_type VARCHAR(100) NOT NULL,
    details TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Company Ratings & Performance Telemetry Table
CREATE TABLE IF NOT EXISTS company_ratings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(150) NOT NULL,
    rating INT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    category VARCHAR(50) NOT NULL,
    feedback TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4. Leave Requests & Clearance Table
CREATE TABLE IF NOT EXISTS leave_requests (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(150) NOT NULL,
    leave_type VARCHAR(50) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason TEXT,
    status VARCHAR(20) DEFAULT 'PENDING',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Payroll Vault & Payslips Table
CREATE TABLE IF NOT EXISTS payslips (
    id INT AUTO_INCREMENT PRIMARY KEY,
    slip_code VARCHAR(30) UNIQUE NOT NULL,
    username VARCHAR(150) NOT NULL,
    pay_period VARCHAR(50) NOT NULL,
    base_salary DECIMAL(10, 2) NOT NULL,
    bonus DECIMAL(10, 2) DEFAULT 0.00,
    tax_deduction DECIMAL(10, 2) DEFAULT 0.00,
    net_pay DECIMAL(10, 2) NOT NULL,
    issued_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Safe Column Upgrades (If migrating from an older schema)
ALTER TABLE employees ADD COLUMN IF NOT EXISTS username VARCHAR(150) UNIQUE;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255) DEFAULT 'matrix2026';
ALTER TABLE employees ADD COLUMN IF NOT EXISTS user_role VARCHAR(50) DEFAULT 'EMPLOYEE';
ALTER TABLE employees ADD COLUMN IF NOT EXISTS photo_url VARCHAR(255) DEFAULT 'https://api.dicebear.com/7.x/bottts/svg?seed=nexus';

-- Seed Initial Operatives
INSERT IGNORE INTO employees (code, name, dept, role, salary, status, username, user_role) VALUES 
('NX-001', 'Thomas Anderson', 'CyberSec', 'Lead Penetration Architect', 6200.00, 'ACTIVE', 'admin@nexus.corp', 'HR_ADMIN'),
('NX-002', 'Trinity Moss', 'NetOps', 'Systems Infiltration Lead', 5800.00, 'ACTIVE', 'trinity@nexus.corp', 'EMPLOYEE'),
('NX-003', 'Motoko Kusanagi', 'AI_Core', 'Neural Defense Commander', 6500.00, 'ON_LEAVE', 'motoko@nexus.corp', 'EMPLOYEE'),
('NX-004', 'David Martinez', 'NetOps', 'Edge Runner Technician', 3900.00, 'ACTIVE', 'david@nexus.corp', 'EMPLOYEE');

-- Seed Initial Company Ratings
INSERT INTO company_ratings (username, rating, category, feedback) VALUES
('trinity@nexus.corp', 5, 'INFRASTRUCTURE', 'Mainframe uptime and security protocols are running at peak efficiency.'),
('motoko@nexus.corp', 4, 'WORK_CULTURE', 'Strong cross-division collaboration between AI_Core and CyberSec.'),
('david@nexus.corp', 5, 'LEADERSHIP', 'Clear sprint objectives and fast hardware provisioning.');

-- Seed Initial Leave Requests
INSERT INTO leave_requests (username, leave_type, start_date, end_date, reason, status) VALUES
('motoko@nexus.corp', 'NEURAL_CALIBRATION', '2026-11-16', '2026-11-20', 'Scheduled cybernetic maintenance and diagnostics.', 'APPROVED'),
('david@nexus.corp', 'VACATION', '2026-11-24', '2026-11-27', 'Off-grid recovery leave.', 'PENDING');

-- Seed Initial Payslips
INSERT IGNORE INTO payslips (slip_code, username, pay_period, base_salary, bonus, tax_deduction, net_pay) VALUES
('PAY-2026-001', 'trinity@nexus.corp', '2026-10 (OCTOBER)', 5800.00, 450.00, 625.00, 5625.00),
('PAY-2026-002', 'motoko@nexus.corp', '2026-10 (OCTOBER)', 6500.00, 600.00, 710.00, 6390.00),
('PAY-2026-003', 'david@nexus.corp', '2026-10 (OCTOBER)', 3900.00, 200.00, 410.00, 3690.00);