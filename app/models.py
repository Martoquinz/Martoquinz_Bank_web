from datetime import datetime
from decimal import Decimal

from flask_login import UserMixin
from sqlalchemy import UniqueConstraint
from werkzeug.security import check_password_hash, generate_password_hash

from app import db

# =========================================================
# USER MODEL
# =========================================================

class User(UserMixin, db.Model):

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)

    password_hash = db.Column(db.String(255), nullable=False)

    role = db.Column(
        db.String(20),
        default="customer",
        nullable=False
    )

    is_active = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )
    profile = db.relationship(
        "CustomerProfile",
        backref="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    accounts = db.relationship(
        "BankAccount",
        backref="owner",
        lazy=True
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


# =========================================================
# CUSTOMER PROFILE MODEL
# =========================================================
class CustomerProfile(db.Model):

    __tablename__ = "customer_profiles"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    full_name = db.Column(
        db.String(150),
        nullable=False
    )

    # Identification details can remain incomplete during onboarding
    national_id = db.Column(
        db.String(30),
        unique=True,
        nullable=True
    )

    # Phone number can be added or updated during KYC verification
    phone = db.Column(
        db.String(30),
        unique=True,
        nullable=True
    )

    address = db.Column(db.String(200))

    occupation = db.Column(db.String(100))

    source_of_funds = db.Column(db.String(150))

    kyc_status = db.Column(
        db.String(20),
        default="PENDING",
        nullable=False
    )

    kyc_comment = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )
# =========================================================
# BANK ACCOUNT MODEL
# =========================================================

class BankAccount(db.Model):

    __tablename__ = "bank_accounts"

    id = db.Column(db.Integer, primary_key=True)

    account_number = db.Column(
        db.String(30),
        unique=True,
        nullable=False
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    account_type = db.Column(
        db.String(30),
        nullable=False
    )

    balance = db.Column(
        db.Numeric(15, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    # Minimum amount required to open this account
    minimum_opening_deposit = db.Column(
        db.Numeric(15, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    # Becomes True after a qualifying opening deposit
    # has been successfully recorded.
    opening_deposit_received = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )

    # PENDING, AWAITING_APPROVAL, ACTIVE,
    # REJECTED or SUSPENDED
    status = db.Column(
        db.String(20),
        default="PENDING",
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )
        # Last month in which savings interest was credited.
    # Format: YYYY-MM
    last_interest_credit_period = db.Column(
        db.String(7),
        nullable=True
    )

    # Last month in which current-account maintenance
    # charges were deducted.
    # Format: YYYY-MM
    last_maintenance_fee_period = db.Column(
        db.String(7),
        nullable=True
    )

    transactions_sent = db.relationship(
        "Transaction",
        foreign_keys="Transaction.sender_account_id",
        backref="sender",
        lazy=True
    )

    transactions_received = db.relationship(
        "Transaction",
        foreign_keys="Transaction.recipient_account_id",
        backref="recipient",
        lazy=True
    )
        # Joint account relationship
    joint_account = db.relationship(
        "JointAccount",
        back_populates="account",
        uselist=False,
        cascade="all, delete-orphan"
    )
    # =========================================================
# SIMULATED MOBILE MONEY WALLET
# =========================================================

class MobileWallet(db.Model):

    __tablename__ = "mobile_wallets"

    id = db.Column(db.Integer, primary_key=True)

    # One wallet per customer
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    # Fictional mobile number
    phone_number = db.Column(
        db.String(30),
        unique=True,
        nullable=False
    )

    balance = db.Column(
        db.Numeric(15, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    # ACTIVE, SUSPENDED or CLOSED
    status = db.Column(
        db.String(20),
        default="ACTIVE",
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    user = db.relationship(
        "User",
        backref=db.backref("mobile_wallet", uselist=False)
    )

    transactions_sent = db.relationship(
        "Transaction",
        foreign_keys="Transaction.sender_wallet_id",
        back_populates="sender_wallet",
        lazy=True
    )

    transactions_received = db.relationship(
        "Transaction",
        foreign_keys="Transaction.recipient_wallet_id",
        back_populates="recipient_wallet",
        lazy=True
    )
# =========================================================
# JOINT ACCOUNT MODEL
# =========================================================

class JointAccount(db.Model):

    __tablename__ = "joint_accounts"

    id = db.Column(db.Integer, primary_key=True)

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        unique=True,
        nullable=False
    )

    # ONE = one additional holder must approve
    # TWO = two additional holders must approve
    # ALL = all accepted holders must approve
    approval_rule = db.Column(
        db.String(20),
        default="ONE",
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    account = db.relationship(
        "BankAccount",
        back_populates="joint_account"
    )

    members = db.relationship(
        "JointAccountMember",
        back_populates="joint_account",
        cascade="all, delete-orphan",
        lazy=True
    )
# =========================================================
# JOINT ACCOUNT MEMBERS
# =========================================================

class JointAccountMember(db.Model):

    __tablename__ = "joint_account_members"

    id = db.Column(db.Integer, primary_key=True)

    joint_account_id = db.Column(
        db.Integer,
        db.ForeignKey("joint_accounts.id"),
        nullable=False
    )

    # Linked customer account.
    # NULL until an invited applicant registers.
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True
    )

    invited_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    # Details supplied during joint-account application
    applicant_name = db.Column(
        db.String(150),
        nullable=False
    )

    applicant_national_id = db.Column(
        db.String(30),
        nullable=True
    )

    applicant_phone = db.Column(
        db.String(30),
        nullable=True
    )

    applicant_email = db.Column(
        db.String(120),
        nullable=False
    )

    # PENDING_REGISTRATION, REGISTERED, VERIFIED
    registration_status = db.Column(
        db.String(30),
        default="PENDING_REGISTRATION",
        nullable=False
    )

    # INVITED, ACCEPTED or DECLINED
    status = db.Column(
        db.String(20),
        default="INVITED",
        nullable=False
    )

    invited_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    responded_at = db.Column(db.DateTime)

    joint_account = db.relationship(
        "JointAccount",
        back_populates="members"
    )

    user = db.relationship(
        "User",
        foreign_keys=[user_id]
    )

    invited_by = db.relationship(
        "User",
        foreign_keys=[invited_by_user_id]
    )

    __table_args__ = (
        UniqueConstraint(
            "joint_account_id",
            "user_id",
            name="unique_joint_account_member"
        ),
    )
# =========================================================
# TRANSACTION MODEL
# =========================================================

class Transaction(db.Model):

    __tablename__ = "transactions"

    id = db.Column(db.Integer, primary_key=True)

    reference = db.Column(
        db.String(50),
        unique=True,
        nullable=False
    )

    sender_account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id")
    )

    recipient_account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id")
    )
        # Mobile wallet sender
    sender_wallet_id = db.Column(
        db.Integer,
        db.ForeignKey("mobile_wallets.id"),
        nullable=True
    )

    # Mobile wallet recipient
    recipient_wallet_id = db.Column(
        db.Integer,
        db.ForeignKey("mobile_wallets.id"),
        nullable=True
    )

    transaction_type = db.Column(
        db.String(30),
        nullable=False
    )

    amount = db.Column(
        db.Numeric(15, 2),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="COMPLETED",
        nullable=False
    )

    description = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )
        # Links a reversal to the original transaction.
    # A transaction can only have one direct reversal.
    reversal_of_transaction_id = db.Column(
        db.Integer,
        db.ForeignKey("transactions.id"),
        unique=True,
        nullable=True
    )

    reversal_of = db.relationship(
        "Transaction",
        remote_side="Transaction.id",
        foreign_keys=[reversal_of_transaction_id],
        backref=db.backref("reversed_by", uselist=False)
    )
    sender_wallet = db.relationship(
        "MobileWallet",
        foreign_keys=[sender_wallet_id],
        back_populates="transactions_sent"
    )

    recipient_wallet = db.relationship(
        "MobileWallet",
        foreign_keys=[recipient_wallet_id],
        back_populates="transactions_received"
    )
# =========================================================
# LARGE INCOMING TRANSACTION REVIEW
# =========================================================

class TransactionReview(db.Model):

    __tablename__ = "transaction_reviews"

    id = db.Column(db.Integer, primary_key=True)

    transaction_id = db.Column(
        db.Integer,
        db.ForeignKey("transactions.id"),
        unique=True,
        nullable=False
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="PENDING",
        nullable=False
    )

    evidence_path = db.Column(db.String(255), nullable=True)

    evidence_filename = db.Column(db.String(255), nullable=True)

    customer_note = db.Column(db.Text, nullable=True)

    submitted_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    reviewed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True
    )

    admin_comment = db.Column(db.Text, nullable=True)

    reviewed_at = db.Column(db.DateTime, nullable=True)

    transaction = db.relationship(
        "Transaction",
        backref=db.backref("review_record", uselist=False)
    )

    customer = db.relationship(
        "User",
        foreign_keys=[user_id]
    )

    reviewer = db.relationship(
        "User",
        foreign_keys=[reviewed_by]
    )

# =========================================================
# CUSTOMER PROFILE DEACTIVATION REQUEST
# =========================================================

class CustomerDeactivationRequest(db.Model):

    __tablename__ = "customer_deactivation_requests"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    reason = db.Column(
        db.Text,
        nullable=False
    )

    # PENDING, APPROVED or REJECTED
    status = db.Column(
        db.String(20),
        default="PENDING",
        nullable=False
    )

    admin_comment = db.Column(
        db.Text,
        nullable=True
    )

    reviewed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True
    )

    requested_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    reviewed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    customer = db.relationship(
        "User",
        foreign_keys=[user_id]
    )

    reviewer = db.relationship(
        "User",
        foreign_keys=[reviewed_by]
    )

# =========================================================
# LOAN MODEL
# =========================================================

class Loan(db.Model):

    __tablename__ = "loans"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        nullable=False
    )

    principal = db.Column(
        db.Numeric(15, 2),
        nullable=False
    )

    interest_rate = db.Column(
        db.Numeric(5, 2),
        default=Decimal("10.00"),
        nullable=False
    )

    outstanding_balance = db.Column(
        db.Numeric(15, 2),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="PENDING",
        nullable=False
    )

    application_date = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    due_date = db.Column(db.DateTime)


# =========================================================
# BANK CARD MODEL
# =========================================================

class BankCard(db.Model):

    __tablename__ = "bank_cards"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        nullable=False
    )

    card_type = db.Column(
        db.String(20),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="PENDING",
        nullable=False
    )

    credit_limit = db.Column(
        db.Numeric(15, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    outstanding_balance = db.Column(
        db.Numeric(15, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )


# =========================================================
# BENEFICIARY MODEL
# =========================================================

class Beneficiary(db.Model):

    __tablename__ = "beneficiaries"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    beneficiary_name = db.Column(
        db.String(150),
        nullable=False
    )

    account_number = db.Column(
        db.String(30),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )


# =========================================================
# NOTIFICATION MODEL
# =========================================================

class Notification(db.Model):

    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    message = db.Column(
        db.Text,
        nullable=False
    )

    is_read = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )
# =========================================================
# CUSTOMER SUPPORT TICKET MODEL
# =========================================================

class SupportTicket(db.Model):

    __tablename__ = "support_tickets"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    category = db.Column(
        db.String(50),
        nullable=True,
        default="OTHER"
    )

    subject = db.Column(
        db.String(200),
        nullable=False
    )

    message = db.Column(
        db.Text,
        nullable=False
    )

    transaction_reference = db.Column(
        db.String(100),
        nullable=True
    )

    status = db.Column(
        db.String(30),
        default="OPEN",
        nullable=False
    )

    admin_response = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )
    # =========================================================
# SUPPORT TICKET CONVERSATION MESSAGES
# =========================================================

class SupportMessage(db.Model):

    __tablename__ = "support_messages"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    ticket_id = db.Column(
        db.Integer,
        db.ForeignKey("support_tickets.id"),
        nullable=False
    )

    sender_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    # CUSTOMER or ADMIN
    sender_role = db.Column(
        db.String(20),
        nullable=False
    )

    message = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    ticket = db.relationship(
        "SupportTicket",
        backref=db.backref(
            "conversation",
            lazy=True,
            cascade="all, delete-orphan"
        )
    )

    sender = db.relationship("User")
# =========================================================
# ACCOUNT MANAGEMENT AUDIT LOG
# =========================================================

class AccountAuditLog(db.Model):

    __tablename__ = "account_audit_logs"

    id = db.Column(db.Integer, primary_key=True)

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        nullable=False
    )

    admin_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    action = db.Column(
        db.String(30),
        nullable=False
    )

    reason = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    account = db.relationship(
        "BankAccount",
        backref=db.backref("audit_logs", lazy=True)
    )

    administrator = db.relationship("User")
# =========================================================
# ACCOUNT CLOSURE REQUESTS
# =========================================================

class AccountClosureRequest(db.Model):

    __tablename__ = "account_closure_requests"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        nullable=False
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    reason = db.Column(
        db.Text,
        nullable=False
    )

    # PENDING, APPROVED or REJECTED
    status = db.Column(
        db.String(20),
        default="PENDING",
        nullable=False
    )

    admin_comment = db.Column(
        db.Text,
        nullable=True
    )

    reviewed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True
    )

    requested_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    reviewed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    account = db.relationship(
        "BankAccount",
        backref=db.backref("closure_requests", lazy=True)
    )

    customer = db.relationship(
        "User",
        foreign_keys=[user_id]
    )

    reviewer = db.relationship(
        "User",
        foreign_keys=[reviewed_by]
    )
    # =========================================================
# PRIVATE SUPPORT INVESTIGATION NOTES
# =========================================================

class SupportInternalNote(db.Model):

    __tablename__ = "support_internal_notes"

    id = db.Column(db.Integer, primary_key=True)

    ticket_id = db.Column(
        db.Integer,
        db.ForeignKey("support_tickets.id"),
        nullable=False
    )

    admin_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    note = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    ticket = db.relationship("SupportTicket")

    administrator = db.relationship("User")


# =========================================================
# SUPPORT CASE ADMINISTRATOR AUDIT LOG
# =========================================================

class SupportAuditLog(db.Model):

    __tablename__ = "support_audit_logs"

    id = db.Column(db.Integer, primary_key=True)

    ticket_id = db.Column(
        db.Integer,
        db.ForeignKey("support_tickets.id"),
        nullable=False
    )

    admin_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    action = db.Column(
        db.String(50),
        nullable=False
    )

    details = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    ticket = db.relationship("SupportTicket")

    administrator = db.relationship("User")
    # =========================================================
# MOBILE WALLET ADMINISTRATIVE AUDIT LOG
# =========================================================

class WalletAuditLog(db.Model):

    __tablename__ = "wallet_audit_logs"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    wallet_id = db.Column(
        db.Integer,
        db.ForeignKey("mobile_wallets.id"),
        nullable=False
    )

    admin_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    action = db.Column(
        db.String(50),
        nullable=False
    )

    reason = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    wallet = db.relationship(
        "MobileWallet",
        backref=db.backref("audit_logs", lazy=True)
    )

    administrator = db.relationship("User")

    # =========================================================
# SUPPORT CASE RESOLUTION RECORDS
# =========================================================

class SupportResolution(db.Model):

    __tablename__ = "support_resolutions"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    ticket_id = db.Column(
        db.Integer,
        db.ForeignKey("support_tickets.id"),
        nullable=False
    )

    admin_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    # Examples:
    # WALLET_INVESTIGATION
    # MISSING_WALLET
    # WRONG_DEPOSIT
    # TRANSACTION_INVESTIGATION
    # BALANCE_DISCREPANCY
    # ACCOUNT_PROTECTION
    # WALLET_PROTECTION
    # LOAN_INVESTIGATION
    resolution_type = db.Column(
        db.String(50),
        nullable=False
    )

    # OPEN, INVESTIGATING, AWAITING_AUTHORIZATION,
    # COMPLETED, REJECTED or CANCELLED
    status = db.Column(
        db.String(30),
        default="OPEN",
        nullable=False
    )

    description = db.Column(
        db.Text,
        nullable=False
    )

    transaction_id = db.Column(
        db.Integer,
        db.ForeignKey("transactions.id"),
        nullable=True
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        nullable=True
    )

    wallet_id = db.Column(
        db.Integer,
        db.ForeignKey("mobile_wallets.id"),
        nullable=True
    )

    amount = db.Column(
        db.Numeric(15, 2),
        nullable=True
    )

    authorization_reference = db.Column(
        db.String(100),
        nullable=True
    )

    outcome = db.Column(
        db.Text,
        nullable=True
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    completed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    ticket = db.relationship(
        "SupportTicket",
        backref=db.backref(
            "resolutions",
            lazy=True
        )
    )

    administrator = db.relationship("User")

    transaction = db.relationship("Transaction")

    account = db.relationship("BankAccount")

    wallet = db.relationship("MobileWallet")

    # =========================================================
# MARTOQUINZ PRECIOUS METALS VAULT
# =========================================================

class PreciousMetal(db.Model):

    __tablename__ = "precious_metals"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(50), unique=True, nullable=False)

    symbol = db.Column(db.String(10), unique=True, nullable=False)

    unit = db.Column(db.String(20), default="GRAM", nullable=False)

    is_active = db.Column(db.Boolean, default=True, nullable=False)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )


class MetalPrice(db.Model):

    __tablename__ = "metal_prices"

    id = db.Column(db.Integer, primary_key=True)

    metal_id = db.Column(
        db.Integer,
        db.ForeignKey("precious_metals.id"),
        nullable=False
    )

    customer_buy_price = db.Column(
        db.Numeric(15, 4),
        nullable=False
    )

    bank_buyback_price = db.Column(
        db.Numeric(15, 4),
        nullable=False
    )

    effective_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    is_active = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    metal = db.relationship(
        "PreciousMetal",
        backref=db.backref("prices", lazy=True)
    )


class MetalHolding(db.Model):

    __tablename__ = "metal_holdings"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    metal_id = db.Column(
        db.Integer,
        db.ForeignKey("precious_metals.id"),
        nullable=False
    )

    quantity_grams = db.Column(
        db.Numeric(20, 6),
        default=Decimal("0"),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False
    )

    customer = db.relationship("User")

    metal = db.relationship("PreciousMetal")

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "metal_id",
            name="unique_customer_metal_holding"
        ),
    )


class MetalTransaction(db.Model):

    __tablename__ = "metal_transactions"

    id = db.Column(db.Integer, primary_key=True)

    reference = db.Column(
        db.String(60),
        unique=True,
        nullable=False
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        nullable=False
    )

    metal_id = db.Column(
        db.Integer,
        db.ForeignKey("precious_metals.id"),
        nullable=False
    )

    transaction_type = db.Column(
        db.String(20),
        nullable=False
    )

    quantity_grams = db.Column(
        db.Numeric(20, 6),
        nullable=False
    )

    price_per_gram = db.Column(
        db.Numeric(15, 4),
        nullable=False
    )

    total_amount = db.Column(
        db.Numeric(15, 2),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="COMPLETED",
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    customer = db.relationship("User")

    account = db.relationship("BankAccount")

    metal = db.relationship("PreciousMetal")

    # =========================================================
# FOREX CURRENCY MODEL
# =========================================================

class ForexCurrency(db.Model):

    __tablename__ = "forex_currencies"

    id = db.Column(db.Integer, primary_key=True)

    currency_code = db.Column(
        db.String(3),
        unique=True,
        nullable=False
    )

    currency_name = db.Column(
        db.String(100),
        nullable=False
    )

    symbol = db.Column(
        db.String(10),
        nullable=True
    )

    is_active = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )
    rates = db.relationship(
        "ForexRate",
        back_populates="currency",
        lazy="select",
        order_by="ForexRate.effective_at.desc()"
    )
# =========================================================
# FOREX EXCHANGE RATE MODEL
# =========================================================

class ForexRate(db.Model):

    __tablename__ = "forex_rates"

    id = db.Column(db.Integer, primary_key=True)

    currency_id = db.Column(
        db.Integer,
        db.ForeignKey("forex_currencies.id"),
        nullable=False
    )

    # KES required to buy one unit of foreign currency
    customer_buy_rate = db.Column(
        db.Numeric(15, 4),
        nullable=False
    )

    # KES paid by the bank for one unit of foreign currency
    bank_buyback_rate = db.Column(
        db.Numeric(15, 4),
        nullable=False
    )

    effective_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    is_active = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    currency = db.relationship(
        "ForexCurrency",
        back_populates="rates"
    )


# =========================================================
# CUSTOMER FOREX WALLET MODEL
# =========================================================

class ForexWallet(db.Model):

    __tablename__ = "forex_wallets"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    currency_id = db.Column(
        db.Integer,
        db.ForeignKey("forex_currencies.id"),
        nullable=False
    )

    balance = db.Column(
        db.Numeric(20, 6),
        default=Decimal("0"),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="ACTIVE",
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False
    )

    customer = db.relationship("User")

    currency = db.relationship("ForexCurrency")

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "currency_id",
            name="unique_customer_forex_wallet"
        ),
    )


# =========================================================
# FOREX TRANSACTION MODEL
# =========================================================

class ForexTransaction(db.Model):

    __tablename__ = "forex_transactions"

    id = db.Column(db.Integer, primary_key=True)

    reference = db.Column(
        db.String(60),
        unique=True,
        nullable=False
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey("bank_accounts.id"),
        nullable=False
    )

    currency_id = db.Column(
        db.Integer,
        db.ForeignKey("forex_currencies.id"),
        nullable=False
    )

    transaction_type = db.Column(
        db.String(20),
        nullable=False
    )

    foreign_amount = db.Column(
        db.Numeric(20, 6),
        nullable=False
    )

    exchange_rate = db.Column(
        db.Numeric(15, 4),
        nullable=False
    )

    kes_amount = db.Column(
        db.Numeric(15, 2),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="COMPLETED",
        nullable=False
    )

    description = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    customer = db.relationship("User")

    account = db.relationship("BankAccount")

    currency = db.relationship("ForexCurrency")