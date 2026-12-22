import calendar
import io
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, send_file, url_for)
from flask_login import current_user, login_required, login_user, logout_user
from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import func, or_, select, update
from werkzeug.utils import secure_filename

from app import db
from app.forms import (AccountApplicationForm, BankCardApplicationForm,
                       LoanApplicationForm, LoginForm, RegistrationForm,
                       SupportTicketForm)
from app.models import (AccountAuditLog, AccountClosureRequest, BankAccount,
                        BankCard, CustomerDeactivationRequest, CustomerProfile,
                        ForexCurrency, ForexRate, ForexTransaction,
                        ForexWallet, JointAccount, JointAccountMember, Loan,
                        MetalHolding, MetalPrice, MetalTransaction,
                        MobileWallet, Notification, PreciousMetal,
                        SupportAuditLog, SupportInternalNote, SupportMessage,
                        SupportTicket, Transaction, TransactionReview, User,
                        WalletAuditLog)

main = Blueprint("main", __name__)


# =====================================================
# ACCOUNT OPENING DEPOSIT REQUIREMENTS
# =====================================================

ACCOUNT_MINIMUM_DEPOSITS = {
    "savings": Decimal("500.00"),
    "current": Decimal("2000.00"),
    "normal": Decimal("200.00")
}


# =====================================================
# ROLE-BASED ACCESS CONTROL
# =====================================================

def admin_required(view_function):

    @wraps(view_function)
    @login_required
    def wrapped_view(*args, **kwargs):

        if current_user.role != "admin":
            abort(403)

        return view_function(*args, **kwargs)

    return wrapped_view


def customer_required(view_function):

    @wraps(view_function)
    @login_required
    def wrapped_view(*args, **kwargs):

        if current_user.role != "customer":

            flash(
                "Customer banking services are not available "
                "to administrator accounts.",
                "warning"
            )

            if current_user.role == "admin":
                return redirect(url_for("main.admin_dashboard"))

            abort(403)

        return view_function(*args, **kwargs)

    return wrapped_view


# =====================================================
# ACCOUNT NUMBER GENERATOR
# =====================================================

def generate_account_number():

    while True:

        account_number = "20" + str(
            secrets.randbelow(900000000) + 100000000
        )

        existing_account = db.session.scalar(
            select(BankAccount).where(
                BankAccount.account_number == account_number
            )
        )

        if not existing_account:
            return account_number
# =====================================================
# SIMULATED MOBILE WALLET NUMBER GENERATOR
# =====================================================


def generate_wallet_number():

    while True:

        # 254000 is an intentionally invalid test prefix.
        # This number cannot be used as a real Kenyan mobile number.
        wallet_number = "254000" + str(
            secrets.randbelow(1000000)
        ).zfill(6)

        existing_wallet = db.session.scalar(
            select(MobileWallet).where(
                MobileWallet.phone_number == wallet_number
            )
        )

        if not existing_wallet:
            return wallet_number

# =====================================================
# PUBLIC HOMEPAGE
# =====================================================

@main.route("/")


def index():

    if current_user.is_authenticated:

        if current_user.role == "admin":
            return redirect(url_for("main.admin_dashboard"))

        if current_user.role == "customer":
            return redirect(url_for("main.dashboard"))

        abort(403)

    return render_template("index.html")


# =====================================================
# PUBLIC CONTACT INFORMATION
# =====================================================

@main.route("/contact")
def contact():

    return render_template(
        "contact.html",
        administrator_email="muriukomartin02@gmail.com",
        support_email="admin@martoquinzbank.com",
        telephone="+254114828788",
        postal_address="P.O. Box 01-02010"
    )


# =====================================================
# CUSTOMER REGISTRATION
# =====================================================

@main.route("/register", methods=["GET", "POST"])
def register():

    if current_user.is_authenticated:

        if current_user.role == "admin":
            return redirect(url_for("main.admin_dashboard"))

        if current_user.role == "customer":
            return redirect(url_for("main.dashboard"))

        abort(403)

    form = RegistrationForm()

    if form.validate_on_submit():

        email = form.email.data.strip().lower()
        username = form.username.data.strip()
        national_id = form.national_id.data.strip().upper()
        phone = form.phone.data.strip()

        existing_email = db.session.scalar(
            select(User).where(User.email == email)
        )

        if existing_email:

            flash(
                "This email address is already registered.",
                "danger"
            )

            return render_template("register.html", form=form)

        existing_username = db.session.scalar(
            select(User).where(User.username == username)
        )

        if existing_username:

            flash(
                "This username is already taken.",
                "danger"
            )

            return render_template("register.html", form=form)

        existing_id = db.session.scalar(
            select(CustomerProfile).where(
                CustomerProfile.national_id == national_id
            )
        )

        if existing_id:

            flash(
                "This identification number is already registered.",
                "danger"
            )

            return render_template("register.html", form=form)

        existing_phone = db.session.scalar(
            select(CustomerProfile).where(
                CustomerProfile.phone == phone
            )
        )

        if existing_phone:

            flash(
                "This mobile number is already registered.",
                "danger"
            )

            return render_template("register.html", form=form)

        user = User(
            username=username,
            email=email,
            role="customer"
        )

        user.set_password(form.password.data)

        profile = CustomerProfile(
            full_name=form.full_name.data.strip(),
            national_id=national_id,
            phone=phone,
            kyc_status="PENDING",
            kyc_comment="Awaiting administrator verification."
        )

        user.profile = profile

        try:

            # 1. SAVE THE CUSTOMER AND PROFILE FIRST
            db.session.add(user)
            db.session.flush()

            # 2. AUTOMATICALLY CREATE A SIMULATED MOBILE WALLET
            wallet = MobileWallet(
                user_id=user.id,
                phone_number=generate_wallet_number(),
                balance=Decimal("0.00"),
                status="ACTIVE"
            )

            db.session.add(wallet)

            # 3. SAVE CUSTOMER, PROFILE AND WALLET TOGETHER
            db.session.commit()

            flash(
                "Registration successful! Your customer profile "
                "has been created and is awaiting identification "
                "verification. You can now log in.",
                "success"
            )

            return redirect(url_for("main.login"))

        except Exception:

            db.session.rollback()

            flash(
                "Registration could not be completed. "
                "Please try again.",
                "danger"
            )

    return render_template("register.html", form=form)


# =====================================================
# LOGIN - ROLE-BASED REDIRECTION
# =====================================================

@main.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:

        if current_user.role == "admin":
            return redirect(url_for("main.admin_dashboard"))

        if current_user.role == "customer":
            return redirect(url_for("main.dashboard"))

        abort(403)

    form = LoginForm()

    if form.validate_on_submit():

        email = form.email.data.strip().lower()

        user = db.session.scalar(
            select(User).where(User.email == email)
        )

        if user and user.check_password(form.password.data):

            if not user.is_active:

                flash(
                    "This account is currently inactive.",
                    "danger"
                )

                return render_template("login.html", form=form)

            if user.role not in ["admin", "customer"]:

                flash(
                    "This account does not have an authorised access role.",
                    "danger"
                )

                return render_template("login.html", form=form)

            login_user(user)

            flash(
                "Welcome to Martoquinz Bank!",
                "success"
            )

            if user.role == "admin":
                return redirect(url_for("main.admin_dashboard"))

            return redirect(url_for("main.dashboard"))

        flash(
            "Incorrect email address or password.",
            "danger"
        )

    return render_template("login.html", form=form)


# =====================================================
# CUSTOMER DASHBOARD
# =====================================================

@main.route("/dashboard")
@customer_required
def dashboard():

    profile = current_user.profile

    mobile_wallet = db.session.scalar(
        select(MobileWallet).where(
            MobileWallet.user_id == current_user.id
        )
    )

    accounts = db.session.scalars(
        select(BankAccount)
        .where(BankAccount.user_id == current_user.id)
        .order_by(BankAccount.created_at.desc())
    ).all()

    active_accounts = [
        account for account in accounts
        if (account.status or "").upper() == "ACTIVE"
    ]

    total_balance = sum(
        (
            account.balance or Decimal("0.00")
            for account in active_accounts
        ),
        Decimal("0.00")
    )

    account_ids = [account.id for account in accounts]

    deposit_total = Decimal("0.00")
    withdrawal_total = Decimal("0.00")
    transaction_count = 0
    recent_transactions = []

    if account_ids:

        transactions = db.session.scalars(
            select(Transaction)
            .where(
                or_(
                    Transaction.sender_account_id.in_(account_ids),
                    Transaction.recipient_account_id.in_(account_ids)
                )
            )
            .order_by(Transaction.created_at.desc())
        ).all()

        completed_transactions = [
            transaction for transaction in transactions
            if (transaction.status or "").upper() == "COMPLETED"
        ]

        transaction_count = len(completed_transactions)

        for transaction in completed_transactions:

            transaction_type = (
                transaction.transaction_type or ""
            ).upper()

            amount = transaction.amount or Decimal("0.00")

            if transaction_type in [
                "DEPOSIT",
                "LOAN_DISBURSEMENT"
            ]:
                deposit_total += amount

            elif transaction_type in [
                "WITHDRAWAL",
                "WITHDRAW"
            ]:
                withdrawal_total += amount

        recent_transactions = transactions[:5]

    loans = db.session.scalars(
        select(Loan)
        .where(Loan.user_id == current_user.id)
        .order_by(Loan.application_date.desc())
    ).all()

    cards = db.session.scalars(
        select(BankCard)
        .where(BankCard.user_id == current_user.id)
        .order_by(BankCard.created_at.desc())
    ).all()

    unread_notifications = db.session.scalar(
        select(func.count(Notification.id))
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False)
        )
    ) or 0

    return render_template(
        "customer/dashboard.html",
        profile=profile,
        mobile_wallet=mobile_wallet,
        accounts=accounts,
        active_accounts=active_accounts,
        total_balance=total_balance,
        deposit_total=deposit_total,
        withdrawal_total=withdrawal_total,
        transaction_count=transaction_count,
        recent_transactions=recent_transactions,
        loans=loans,
        cards=cards,
        unread_notifications=unread_notifications
    )
    # =========================================================
# MARTOQUINZ PRECIOUS METALS VAULT
# CUSTOMER SERVICES
# SIMULATION ONLY
# =========================================================


@main.route("/precious-metals")
@customer_required
def precious_metals():

    metals = db.session.scalars(
        select(PreciousMetal)
        .where(PreciousMetal.is_active.is_(True))
        .order_by(PreciousMetal.name.asc())
    ).all()

    # Get the latest active price for each metal.
    metal_prices = {}

    for metal in metals:

        price = db.session.scalar(
            select(MetalPrice)
            .where(
                MetalPrice.metal_id == metal.id,
                MetalPrice.is_active.is_(True)
            )
            .order_by(MetalPrice.effective_at.desc())
            .limit(1)
        )

        if price:
            metal_prices[metal.id] = price

    # Customer's active savings accounts only.
    savings_accounts = db.session.scalars(
        select(BankAccount)
        .where(
            BankAccount.user_id == current_user.id,
            BankAccount.account_type == "savings",
            BankAccount.status == "ACTIVE"
        )
        .order_by(BankAccount.created_at.desc())
    ).all()

    holdings = db.session.scalars(
        select(MetalHolding)
        .where(
            MetalHolding.user_id == current_user.id
        )
        .order_by(MetalHolding.updated_at.desc())
    ).all()

    history = db.session.scalars(
        select(MetalTransaction)
        .where(
            MetalTransaction.user_id == current_user.id
        )
        .order_by(MetalTransaction.created_at.desc())
        .limit(30)
    ).all()

    return render_template(
        "customer/precious_metals.html",
        metals=metals,
        metal_prices=metal_prices,
        savings_accounts=savings_accounts,
        holdings=holdings,
        history=history
    )


# =========================================================
# BUY PRECIOUS METALS
# =========================================================

@main.route(
    "/precious-metals/buy",
    methods=["POST"]
)
@customer_required
def buy_precious_metal():

    try:

        metal_id = int(request.form.get("metal_id", ""))
        account_id = int(request.form.get("account_id", ""))

        quantity = Decimal(
            request.form.get("quantity", "").strip()
        )

        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("Invalid quantity.")

        quantity = quantity.quantize(
            Decimal("0.000001"),
            rounding=ROUND_HALF_UP
        )

        if quantity <= 0:
            raise ValueError("Invalid quantity.")

    except (ValueError, InvalidOperation, TypeError):

        flash(
            "Enter a valid metal quantity and account.",
            "danger"
        )

        return redirect(url_for("main.precious_metals"))

    try:

        account = db.session.scalar(
            select(BankAccount)
            .where(
                BankAccount.id == account_id,
                BankAccount.user_id == current_user.id,
                BankAccount.account_type == "savings",
                BankAccount.status == "ACTIVE"
            )
            .with_for_update()
        )

        if not account:

            flash(
                "Select one of your active savings accounts.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        metal = db.session.scalar(
            select(PreciousMetal).where(
                PreciousMetal.id == metal_id,
                PreciousMetal.is_active.is_(True)
            )
        )

        if not metal:

            flash(
                "This precious metal is currently unavailable.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        price = db.session.scalar(
            select(MetalPrice)
            .where(
                MetalPrice.metal_id == metal.id,
                MetalPrice.is_active.is_(True)
            )
            .order_by(MetalPrice.effective_at.desc())
            .limit(1)
        )

        if not price:

            flash(
                "No active demonstration price is available.",
                "warning"
            )

            return redirect(url_for("main.precious_metals"))

        unit_price = Decimal(str(price.customer_buy_price))

        if unit_price <= 0:

            flash(
                "The metal price is currently invalid.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        total_amount = (
            quantity * unit_price
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        current_balance = Decimal(
            str(account.balance or "0.00")
        )

        if current_balance < total_amount:

            flash(
                f"Insufficient savings balance. "
                f"Required: KES {total_amount:,.2f}.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        # Find or create the customer's metal holding.
        holding = db.session.scalar(
            select(MetalHolding)
            .where(
                MetalHolding.user_id == current_user.id,
                MetalHolding.metal_id == metal.id
            )
            .with_for_update()
        )

        if not holding:

            holding = MetalHolding(
                user_id=current_user.id,
                metal_id=metal.id,
                quantity_grams=Decimal("0")
            )

            db.session.add(holding)
            db.session.flush()

        # Deduct money and credit the metal holding.
        account.balance = current_balance - total_amount

        holding.quantity_grams = (
            Decimal(str(holding.quantity_grams))
            + quantity
        )

        transaction = MetalTransaction(
            reference="MQM" + secrets.token_hex(8).upper(),
            user_id=current_user.id,
            account_id=account.id,
            metal_id=metal.id,
            transaction_type="BUY",
            quantity_grams=quantity,
            price_per_gram=unit_price,
            total_amount=total_amount,
            status="COMPLETED"
        )

        db.session.add(transaction)

        db.session.commit()

        flash(
            f"Successfully purchased {quantity} grams of "
            f"{metal.name} for KES {total_amount:,.2f}.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Precious metals purchase failed."
        )

        flash(
            "The purchase could not be completed. "
            "No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.precious_metals"))


# =========================================================
# SELL / LIQUIDATE PRECIOUS METALS
# =========================================================

@main.route(
    "/precious-metals/sell",
    methods=["POST"]
)
@customer_required
def sell_precious_metal():

    try:

        metal_id = int(request.form.get("metal_id", ""))
        account_id = int(request.form.get("account_id", ""))

        quantity = Decimal(
            request.form.get("quantity", "").strip()
        )

        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("Invalid quantity.")

        quantity = quantity.quantize(
            Decimal("0.000001"),
            rounding=ROUND_HALF_UP
        )

        if quantity <= 0:
            raise ValueError("Invalid quantity.")

    except (ValueError, InvalidOperation, TypeError):

        flash(
            "Enter a valid metal quantity and savings account.",
            "danger"
        )

        return redirect(url_for("main.precious_metals"))

    try:

        account = db.session.scalar(
            select(BankAccount)
            .where(
                BankAccount.id == account_id,
                BankAccount.user_id == current_user.id,
                BankAccount.account_type == "savings",
                BankAccount.status == "ACTIVE"
            )
            .with_for_update()
        )

        if not account:

            flash(
                "Select one of your active savings accounts.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        metal = db.session.scalar(
            select(PreciousMetal).where(
                PreciousMetal.id == metal_id,
                PreciousMetal.is_active.is_(True)
            )
        )

        if not metal:

            flash(
                "This precious metal is currently unavailable.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        price = db.session.scalar(
            select(MetalPrice)
            .where(
                MetalPrice.metal_id == metal.id,
                MetalPrice.is_active.is_(True)
            )
            .order_by(MetalPrice.effective_at.desc())
            .limit(1)
        )

        if not price:

            flash(
                "No active demonstration buyback price is available.",
                "warning"
            )

            return redirect(url_for("main.precious_metals"))

        unit_price = Decimal(str(price.bank_buyback_price))

        if unit_price <= 0:

            flash(
                "The bank buyback price is currently invalid.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        holding = db.session.scalar(
            select(MetalHolding)
            .where(
                MetalHolding.user_id == current_user.id,
                MetalHolding.metal_id == metal.id
            )
            .with_for_update()
        )

        if not holding:

            flash(
                "You do not hold this precious metal.",
                "warning"
            )

            return redirect(url_for("main.precious_metals"))

        available_quantity = Decimal(
            str(holding.quantity_grams)
        )

        if quantity > available_quantity:

            flash(
                f"Insufficient metal holding. "
                f"Available: {available_quantity} grams.",
                "danger"
            )

            return redirect(url_for("main.precious_metals"))

        total_amount = (
            quantity * unit_price
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        # Reduce the customer's metal holding.
        holding.quantity_grams = (
            available_quantity - quantity
        )

        # Credit the customer's savings account.
        current_balance = Decimal(
            str(account.balance or "0.00")
        )

        account.balance = current_balance + total_amount

        transaction = MetalTransaction(
            reference="MQM" + secrets.token_hex(8).upper(),
            user_id=current_user.id,
            account_id=account.id,
            metal_id=metal.id,
            transaction_type="SELL",
            quantity_grams=quantity,
            price_per_gram=unit_price,
            total_amount=total_amount,
            status="COMPLETED"
        )

        db.session.add(transaction)

        db.session.commit()

        flash(
            f"Successfully sold {quantity} grams of "
            f"{metal.name}. KES {total_amount:,.2f} "
            f"has been credited to your savings account.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Precious metals liquidation failed."
        )

        flash(
            "The liquidation could not be completed. "
            "No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.precious_metals"))
    # =====================================================
# CUSTOMER BANK CARD APPLICATION
# =====================================================

@main.route("/cards/apply", methods=["GET", "POST"])
@customer_required
def apply_for_bank_card():

    form = BankCardApplicationForm()

    # Retrieve only this customer's active accounts
    accounts = db.session.scalars(
        select(BankAccount)
        .where(
            BankAccount.user_id == current_user.id,
            BankAccount.status == "ACTIVE"
        )
        .order_by(BankAccount.created_at.desc())
    ).all()

    # Populate account selection dynamically
    form.account_id.choices = [
        (
            account.id,
            f"{account.account_number} - {account.account_type.title()}"
        )
        for account in accounts
    ]

    if form.validate_on_submit():

        account = db.session.scalar(
            select(BankAccount).where(
                BankAccount.id == form.account_id.data,
                BankAccount.user_id == current_user.id,
                BankAccount.status == "ACTIVE"
            )
        )

        if not account:
            flash("Please select a valid active bank account.", "danger")
            return redirect(url_for("main.apply_for_bank_card"))

        card_type = form.card_type.data.upper()

        # Check for an existing pending or active card
        existing_card = db.session.scalar(
            select(BankCard).where(
                BankCard.user_id == current_user.id,
                BankCard.account_id == account.id,
                BankCard.card_type == card_type,
                BankCard.status.in_(["PENDING", "ACTIVE"])
            )
        )

        if existing_card:

            if existing_card.status.upper() == "PENDING":
                flash(
                    "You already have a pending application for this card.",
                    "warning"
                )
            else:
                flash(
                    "You already have an active card of this type "
                    "linked to this account.",
                    "warning"
                )

            return redirect(url_for("main.apply_for_bank_card"))

        # Create new card application
        card = BankCard(
            user_id=current_user.id,
            account_id=account.id,
            card_type=card_type,
            status="PENDING",
            credit_limit=Decimal("0.00"),
            outstanding_balance=Decimal("0.00")
        )

        try:

            db.session.add(card)
            db.session.commit()

            flash(
                "Your bank card application has been submitted "
                "successfully. Await administrator approval.",
                "success"
            )

            return redirect(url_for("main.dashboard"))

        except Exception:

            db.session.rollback()

            flash(
                "Unable to submit your card application. "
                "Please try again.",
                "danger"
            )

    return render_template(
        "customer/apply_card.html",
        form=form,
        accounts=accounts
    )

# =====================================================
# CUSTOMER MY BANK CARDS
# =====================================================

@main.route("/cards")
@customer_required
def my_bank_cards():

    # Retrieve only this customer's bank cards
    cards = db.session.scalars(
        select(BankCard)
        .where(
            BankCard.user_id == current_user.id
        )
        .order_by(BankCard.created_at.desc())
    ).all()

    # Collect account IDs linked to the customer's cards
    account_ids = {
        card.account_id
        for card in cards
        if card.account_id is not None
    }

    accounts = {}

    if account_ids:

        # Retrieve only active accounts belonging to this customer
        customer_accounts = db.session.scalars(
            select(BankAccount).where(
                BankAccount.id.in_(account_ids),
                BankAccount.user_id == current_user.id,
                BankAccount.status == "ACTIVE"
            )
        ).all()

        # Build dictionary indexed by account ID
        accounts = {
            account.id: account
            for account in customer_accounts
        }

    return render_template(
        "customer/bank_cards.html",
        cards=cards,
        accounts=accounts
    )

# =====================================================
# CREDIT CARD LIMIT CALCULATION
# =====================================================

def calculate_credit_card_limit(account_id):

    today = datetime.utcnow()

    # First day of the current month
    current_month_start = datetime(
        today.year,
        today.month,
        1
    )

    # Beginning of the six previous complete months
    start_date = current_month_start

    for _ in range(6):

        if start_date.month == 1:

            start_date = datetime(
                start_date.year - 1,
                12,
                1
            )

        else:

            start_date = datetime(
                start_date.year,
                start_date.month - 1,
                1
            )

    # Calculate eligible deposits
    total_deposits = db.session.scalar(
        select(
            func.coalesce(
                func.sum(Transaction.amount),
                0
            )
        ).where(
            Transaction.recipient_account_id == account_id,

            Transaction.transaction_type == "DEPOSIT",

            Transaction.status == "COMPLETED",

            Transaction.created_at >= start_date,

            Transaction.created_at < current_month_start,

            # Exclude reversal transactions
            Transaction.reversal_of_transaction_id.is_(None),

            # Exclude deposits that were reversed
            ~Transaction.reversed_by.has(),

            # Exclude wallet-related transactions
            Transaction.sender_wallet_id.is_(None),

            Transaction.recipient_wallet_id.is_(None)
        )
    ) or Decimal("0.00")

    total_deposits = Decimal(
        str(total_deposits)
    )

    # Six-month average, including zero-deposit months
    average_monthly_deposits = (
        total_deposits / Decimal("6")
    )

    # Simulation credit limit: 50% of average
    credit_limit = (
        average_monthly_deposits * Decimal("0.50")
    ).quantize(Decimal("0.01"))

    return {
        "total_deposits": total_deposits,
        "average_monthly_deposits": average_monthly_deposits,
        "credit_limit": credit_limit
    }
    # =====================================================
# ADMIN: APPROVE BANK CARD APPLICATION
# =====================================================

@main.route(
    "/admin/cards/<int:card_id>/approve",
    methods=["POST"]
)
@admin_required
def approve_bank_card(card_id):

    card = db.session.scalar(
    select(BankCard)
    .where(BankCard.id == card_id)
    .with_for_update()
)

    if card is None:
        abort(404)

    if card.status != "PENDING":

        flash(
            "This card application has already been processed.",
            "warning"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == card.account_id,
            BankAccount.user_id == card.user_id,
            BankAccount.status == "ACTIVE"
        )
    )

    if account is None:

        flash(
            "The customer's linked bank account is unavailable "
            "or inactive.",
            "danger"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    try:

        card_type = (card.card_type or "").upper()

        if card_type == "DEBIT":

            application_fee = Decimal("600.00")
            credit_limit = Decimal("0.00")

        elif card_type == "CREDIT":

            application_fee = Decimal("1000.00")

            eligibility = calculate_credit_card_limit(
                account.id
            )

            credit_limit = eligibility["credit_limit"]

            if credit_limit <= Decimal("0.00"):

                flash(
                    "Credit card approval denied. "
                    "The customer has no eligible deposits "
                    "during the assessment period.",
                    "danger"
                )

                return redirect(
                    url_for("main.admin_cards")
                )

        else:

            flash(
                "Invalid card type.",
                "danger"
            )

            return redirect(
                url_for("main.admin_cards")
            )
                    # Prevent duplicate application fee charges
        fee_description = (
            f"{card_type} card application fee "
            f"for card #{card.id}."
        )

        existing_fee = db.session.scalar(
            select(Transaction.id).where(
                Transaction.transaction_type == "CARD_APPLICATION_FEE",
                Transaction.description == fee_description,
                Transaction.status == "COMPLETED"
            ).limit(1)
        )

        if existing_fee is not None:

            flash(
                "An application fee has already been recorded "
                "for this card. No additional charge was made.",
                "danger"
            )

            return redirect(
                url_for("main.admin_cards")
            )

        # Check the customer's available balance
        current_balance = (
            account.balance or Decimal("0.00")
        )

        if current_balance < application_fee:

            flash(
                f"Approval denied. The customer needs at least "
                f"KES {application_fee:,.2f} in the linked account "
                f"to pay the application fee.",
                "danger"
            )

            return redirect(
                url_for("main.admin_cards")
            )

        # Deduct the application fee
        account.balance = (
            current_balance - application_fee
        )

        # Activate the card
        card.status = "ACTIVE"

        card.credit_limit = credit_limit

        # Record the application fee transaction
        transaction = Transaction(
            reference="MQC" + secrets.token_hex(8).upper(),
            sender_account_id=account.id,
            recipient_account_id=None,
            transaction_type="CARD_APPLICATION_FEE",
            amount=application_fee,
            status="COMPLETED",
            description=fee_description
        )

        db.session.add(transaction)

        # Administrator audit record
        audit = AccountAuditLog(
            account_id=account.id,
            admin_user_id=current_user.id,
            action="CARD_APPROVED",
            reason=(
                f"{card_type} card application #{card.id} approved. "
                f"Application fee: KES {application_fee:,.2f}. "
                f"Assigned credit limit: KES {credit_limit:,.2f}."
            )
        )

        db.session.add(audit)

        # Additional credit-limit audit record
        if card_type == "CREDIT":

            db.session.add(
                AccountAuditLog(
                    account_id=account.id,
                    admin_user_id=current_user.id,
                    action="CREDIT_LIMIT_ASSIGNED",
                    reason=(
                        f"Credit limit of KES {credit_limit:,.2f} "
                        f"assigned to credit card #{card.id}."
                    )
                )
            )

        # Notify customer
        notification_message = (
            f"Your {card_type.lower()} card application "
            f"has been approved. "
            f"KES {application_fee:,.2f} has been charged "
            f"to your bank account."
        )

        if card_type == "CREDIT":

            notification_message += (
                f" Your assigned credit limit is "
                f"KES {credit_limit:,.2f}."
            )

        else:

            notification_message += (
                " Your debit card is now active."
            )

        notification = Notification(
            user_id=card.user_id,
            message=notification_message
        )

        db.session.add(notification)

        # Commit all changes together
        db.session.commit()

        flash(
            f"Card #{card.id} approved successfully. "
            f"KES {application_fee:,.2f} application fee charged.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Bank card approval failed for card ID %s",
            card_id
        )

        flash(
            "Card approval failed. No changes were saved.",
            "danger"
        )

    return redirect(
        url_for("main.admin_cards")
    )
    # =====================================================
# ADMIN: REJECT BANK CARD APPLICATION
# =====================================================

@main.route(
    "/admin/cards/<int:card_id>/reject",
    methods=["POST"]
)
@admin_required
def reject_bank_card(card_id):

    card = db.session.get(
        BankCard,
        card_id
    )

    if card is None:
        abort(404)

    if card.status != "PENDING":

        flash(
            "This card application has already been processed.",
            "warning"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    reason = request.form.get(
        "reason", ""
    ).strip()

    if not reason or len(reason) > 500:

        flash(
            "Please provide a rejection reason "
            "of no more than 500 characters.",
            "danger"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    try:

        card.status = "REJECTED"

        audit = AccountAuditLog(
            account_id=card.account_id,
            admin_user_id=current_user.id,
            action="CARD_REJECTED",
            reason=(
                f"Card application #{card.id} rejected. "
                f"Reason: {reason}"
            )
        )

        notification = Notification(
            user_id=card.user_id,
            message=(
                f"Your {card.card_type.lower()} card application "
                f"has been rejected. Reason: {reason}"
            )
        )

        db.session.add(audit)
        db.session.add(notification)

        db.session.commit()

        flash(
            f"Card application #{card.id} rejected successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Bank card rejection failed for card ID %s",
            card_id
        )

        flash(
            "Unable to reject this card application.",
            "danger"
        )

    return redirect(
        url_for("main.admin_cards")
    )
    # =====================================================
# ADMIN: SUSPEND BANK CARD
# =====================================================

@main.route(
    "/admin/cards/<int:card_id>/suspend",
    methods=["POST"]
)
@admin_required
def suspend_bank_card(card_id):

    card = db.session.get(
        BankCard,
        card_id
    )

    if card is None:
        abort(404)

    if card.status != "ACTIVE":

        flash(
            "Only active cards can be suspended.",
            "warning"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    reason = request.form.get(
        "reason", ""
    ).strip()

    if not reason or len(reason) > 500:

        flash(
            "Please provide a valid suspension reason.",
            "danger"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    try:

        card.status = "SUSPENDED"

        audit = AccountAuditLog(
            account_id=card.account_id,
            admin_user_id=current_user.id,
            action="CARD_SUSPENDED",
            reason=(
                f"Card #{card.id} suspended. Reason: {reason}"
            )
        )

        notification = Notification(
            user_id=card.user_id,
            message=(
                f"Your {card.card_type.lower()} card "
                f"has been suspended. Reason: {reason}"
            )
        )

        db.session.add(audit)
        db.session.add(notification)

        db.session.commit()

        flash(
            f"Card #{card.id} suspended successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Bank card suspension failed for card ID %s",
            card_id
        )

        flash(
            "Unable to suspend this card.",
            "danger"
        )

    return redirect(
        url_for("main.admin_cards")
    )
    # =====================================================
# ADMIN: REACTIVATE BANK CARD
# =====================================================

@main.route(
    "/admin/cards/<int:card_id>/reactivate",
    methods=["POST"]
)
@admin_required
def reactivate_bank_card(card_id):

    card = db.session.get(
        BankCard,
        card_id
    )

    if card is None:
        abort(404)

    if card.status != "SUSPENDED":

        flash(
            "Only suspended cards can be reactivated.",
            "warning"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    reason = request.form.get(
        "reason", ""
    ).strip()

    if not reason or len(reason) > 500:

        flash(
            "Please provide a valid reactivation reason.",
            "danger"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == card.account_id,
            BankAccount.user_id == card.user_id,
            BankAccount.status == "ACTIVE"
        )
    )

    if account is None:

        flash(
            "The linked bank account is unavailable or inactive. "
            "The card cannot be reactivated.",
            "danger"
        )

        return redirect(
            url_for("main.admin_cards")
        )

    try:

        card.status = "ACTIVE"

        audit = AccountAuditLog(
            account_id=card.account_id,
            admin_user_id=current_user.id,
            action="CARD_REACTIVATED",
            reason=(
                f"Card #{card.id} reactivated. Reason: {reason}"
            )
        )

        notification = Notification(
            user_id=card.user_id,
            message=(
                f"Your {card.card_type.lower()} card "
                "has been reactivated successfully."
            )
        )

        db.session.add(audit)
        db.session.add(notification)

        db.session.commit()

        flash(
            f"Card #{card.id} reactivated successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Bank card reactivation failed for card ID %s",
            card_id
        )

        flash(
            "Unable to reactivate this card.",
            "danger"
        )

    return redirect(
        url_for("main.admin_cards")
    )
# =====================================================
# CUSTOMER: NOTIFICATION CENTRE
# =====================================================

@main.route("/notifications")
@customer_required
def customer_notifications():

    notifications = db.session.scalars(
        select(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False)
        )
        .order_by(Notification.created_at.desc())
    ).all()

    unread_notifications = len(notifications)

    return render_template(
        "customer/notifications.html",
        notifications=notifications,
        unread_notifications=unread_notifications
    )


# =====================================================
# CUSTOMER: OPEN AND READ NOTIFICATION
# =====================================================

@main.route("/notifications/<int:notification_id>")
@customer_required
def open_notification(notification_id):

    notification = db.session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id
        )
    )

    if notification is None:
        abort(404)

    if not notification.is_read:

        notification.is_read = True
        db.session.commit()

    return render_template(
        "customer/notification_detail.html",
        notification=notification
    )
# =====================================================
# CUSTOMER: BANK TO MOBILE WALLET TRANSFER
# =====================================================

@main.route(
    "/mobile-wallet/transfer-from-bank",
    methods=["POST"]
)
@customer_required
def wallet_transfer_from_bank():

    wallet = db.session.scalar(
        select(MobileWallet).where(
            MobileWallet.user_id == current_user.id
        )
    )

    if not wallet:
        flash("Mobile wallet not found.", "danger")
        return redirect(url_for("main.dashboard"))

    if (wallet.status or "").upper() != "ACTIVE":
        flash("Your mobile wallet is not active.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    # VALIDATE BANK ACCOUNT SELECTION
    account_id = request.form.get("account_id")

    try:
        account_id = int(account_id)
    except (ValueError, TypeError):
        flash("Please select a valid bank account.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if not account or (account.status or "").upper() != "ACTIVE":
        flash("Selected bank account is unavailable.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    # VALIDATE AMOUNT
    amount_input = request.form.get("amount", "").strip()

    try:
        amount = Decimal(amount_input)

        if (
            not amount.is_finite()
            or amount <= Decimal("0.00")
            or amount != amount.quantize(Decimal("0.01"))
        ):
            raise InvalidOperation

    except (InvalidOperation, ValueError):
        flash(
            "Enter a valid amount with a maximum of two decimal places.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    # CHECK BANK BALANCE
    account_balance = account.balance or Decimal("0.00")

    if account_balance < amount:
        flash(
            "Insufficient funds in your selected bank account.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    # PROCESS TRANSFER
    try:

        account.balance = account_balance - amount

        wallet.balance = (
            wallet.balance or Decimal("0.00")
        ) + amount

        reference = "MW" + secrets.token_hex(8).upper()

        transaction = Transaction(
            reference=reference,
            sender_account_id=account.id,
            recipient_wallet_id=wallet.id,
            transaction_type="BANK_TO_WALLET",
            amount=amount,
            status="COMPLETED",
            description=(
                "Simulated transfer from bank account "
                "to mobile wallet."
            )
        )

        db.session.add(transaction)
        db.session.commit()

        flash(
            f"Transfer successful! KES {amount:,.2f} "
            f"has been transferred to your mobile wallet. "
            f"Reference: {reference}",
            "success"
        )

    except Exception:
        db.session.rollback()

        flash(
            "The transfer could not be completed. "
            "No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.mobile_wallet"))


# =====================================================
# CUSTOMER: MOBILE WALLET TO BANK TRANSFER
# =====================================================

@main.route(
    "/mobile-wallet/transfer-to-bank",
    methods=["POST"]
)
@customer_required
def wallet_transfer_to_bank():

    wallet = db.session.scalar(
        select(MobileWallet).where(
            MobileWallet.user_id == current_user.id
        )
    )

    if not wallet:
        flash("Mobile wallet not found.", "danger")
        return redirect(url_for("main.dashboard"))

    if (wallet.status or "").upper() != "ACTIVE":
        flash("Your mobile wallet is not active.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    # VALIDATE DESTINATION ACCOUNT
    account_id = request.form.get("account_id")

    try:
        account_id = int(account_id)
    except (ValueError, TypeError):
        flash("Please select a valid bank account.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if not account or (account.status or "").upper() != "ACTIVE":
        flash("Selected bank account is unavailable.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    # VALIDATE AMOUNT
    amount_input = request.form.get("amount", "").strip()

    try:
        amount = Decimal(amount_input)

        if (
            not amount.is_finite()
            or amount <= Decimal("0.00")
            or amount != amount.quantize(Decimal("0.01"))
        ):
            raise InvalidOperation

    except (InvalidOperation, ValueError):
        flash(
            "Enter a valid amount with a maximum of two decimal places.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    wallet_balance = wallet.balance or Decimal("0.00")

    if wallet_balance < amount:
        flash(
            "Insufficient funds in your mobile wallet.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    # PROCESS TRANSFER
    try:

        wallet.balance = wallet_balance - amount

        account.balance = (
            account.balance or Decimal("0.00")
        ) + amount

        reference = "WB" + secrets.token_hex(8).upper()

        transaction = Transaction(
            reference=reference,
            sender_wallet_id=wallet.id,
            recipient_account_id=account.id,
            transaction_type="WALLET_TO_BANK",
            amount=amount,
            status="COMPLETED",
            description=(
                "Simulated transfer from mobile wallet "
                "to bank account."
            )
        )

        db.session.add(transaction)
        db.session.commit()

        flash(
            f"Transfer successful! KES {amount:,.2f} "
            f"has been transferred to your bank account. "
            f"Reference: {reference}",
            "success"
        )

    except Exception:
        db.session.rollback()

        flash(
            "Transfer failed. No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.mobile_wallet"))


# =====================================================
# CUSTOMER: MOBILE WALLET TO MOBILE WALLET TRANSFER
# =====================================================

@main.route(
    "/mobile-wallet/send-money",
    methods=["POST"]
)
@customer_required
def wallet_send_money():

    sender_wallet = db.session.scalar(
        select(MobileWallet).where(
            MobileWallet.user_id == current_user.id
        )
    )

    if not sender_wallet:
        flash("Your mobile wallet was not found.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    if (sender_wallet.status or "").upper() != "ACTIVE":
        flash("Your mobile wallet is not active.", "danger")
        return redirect(url_for("main.mobile_wallet"))

    # GET RECIPIENT WALLET NUMBER
    recipient_number = request.form.get(
        "recipient_number", ""
    ).strip()

    if not recipient_number:
        flash(
            "Enter the recipient's wallet number.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    recipient_wallet = db.session.scalar(
        select(MobileWallet).where(
            MobileWallet.phone_number == recipient_number
        )
    )

    if not recipient_wallet:
        flash(
            "Recipient mobile wallet was not found.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    if recipient_wallet.id == sender_wallet.id:
        flash(
            "You cannot transfer money to your own wallet.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    if (recipient_wallet.status or "").upper() != "ACTIVE":
        flash(
            "The recipient's mobile wallet is not active.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    # VALIDATE AMOUNT
    amount_input = request.form.get("amount", "").strip()

    try:
        amount = Decimal(amount_input)

        if (
            not amount.is_finite()
            or amount <= Decimal("0.00")
            or amount != amount.quantize(Decimal("0.01"))
        ):
            raise InvalidOperation

    except (InvalidOperation, ValueError):
        flash(
            "Enter a valid amount with a maximum of two decimal places.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    sender_balance = (
        sender_wallet.balance or Decimal("0.00")
    )

    if sender_balance < amount:
        flash(
            "Insufficient funds in your mobile wallet.",
            "danger"
        )
        return redirect(url_for("main.mobile_wallet"))

    # PROCESS TRANSFER
    try:

        sender_wallet.balance = sender_balance - amount

        recipient_wallet.balance = (
            recipient_wallet.balance or Decimal("0.00")
        ) + amount

        reference = "WW" + secrets.token_hex(8).upper()

        transaction = Transaction(
            reference=reference,
            sender_wallet_id=sender_wallet.id,
            recipient_wallet_id=recipient_wallet.id,
            transaction_type="WALLET_TO_WALLET",
            amount=amount,
            status="COMPLETED",
            description=(
                "Simulated mobile wallet transfer "
                f"to wallet {recipient_wallet.phone_number}."
            )
        )

        db.session.add(transaction)
        db.session.commit()

        flash(
            f"Transfer successful! KES {amount:,.2f} "
            f"sent to wallet {recipient_number}. "
            f"Reference: {reference}",
            "success"
        )

    except Exception:
        db.session.rollback()

        flash(
            "Transfer failed. No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.mobile_wallet"))

# =====================================================
# CUSTOMER MOBILE WALLET DASHBOARD
# =====================================================

@main.route("/mobile-wallet")
@customer_required
def mobile_wallet():

    # Get the logged-in customer's wallet
    wallet = MobileWallet.query.filter_by(
        user_id=current_user.id
    ).first()

    # Check whether the customer has a wallet
    if wallet is None:

        flash(
            "Your mobile wallet has not been created yet. "
            "Please contact customer support.",
            "warning"
        )

        return redirect(url_for("main.dashboard"))

    # Get the customer's active bank accounts
    accounts = BankAccount.query.filter_by(
        user_id=current_user.id,
        status="ACTIVE"
    ).order_by(
        BankAccount.created_at.desc()
    ).all()

    return render_template(
        "customer/mobile_wallet.html",
        wallet=wallet,
        accounts=accounts
    )
# =====================================================
# CUSTOMER: MOBILE WALLET TRANSACTION HISTORY
# =====================================================

@main.route("/mobile-wallet/transactions")
@customer_required
def wallet_transactions():

    wallet = db.session.scalar(
        select(MobileWallet).where(
            MobileWallet.user_id == current_user.id
        )
    )

    if not wallet:
        flash("Mobile wallet not found.", "warning")
        return redirect(url_for("main.dashboard"))

    transactions = db.session.scalars(
        select(Transaction)
        .where(
            or_(
                Transaction.sender_wallet_id == wallet.id,
                Transaction.recipient_wallet_id == wallet.id
            )
        )
        .order_by(Transaction.created_at.desc())
    ).all()

    wallet_history = []

    for transaction in transactions:

        if transaction.sender_wallet_id == wallet.id:

            direction = "OUT"
            counterparty = "External destination"

            if transaction.recipient_wallet_id:

                other_wallet = db.session.get(
                    MobileWallet,
                    transaction.recipient_wallet_id
                )

                if other_wallet:
                    counterparty = other_wallet.phone_number

            elif transaction.recipient_account_id:

                other_account = db.session.get(
                    BankAccount,
                    transaction.recipient_account_id
                )

                if other_account:
                    counterparty = other_account.account_number

        else:

            direction = "IN"
            counterparty = "External source"

            if transaction.sender_wallet_id:

                other_wallet = db.session.get(
                    MobileWallet,
                    transaction.sender_wallet_id
                )

                if other_wallet:
                    counterparty = other_wallet.phone_number

            elif transaction.sender_account_id:

                other_account = db.session.get(
                    BankAccount,
                    transaction.sender_account_id
                )

                if other_account:
                    counterparty = other_account.account_number

        wallet_history.append({
            "reference": transaction.reference,
            "type": transaction.transaction_type,
            "amount": transaction.amount,
            "direction": direction,
            "counterparty": counterparty,
            "status": transaction.status,
            "date": transaction.created_at
        })

    return render_template(
        "customer/mobile_wallet_transactions.html",
        wallet=wallet,
        transactions=wallet_history
    )


# =====================================================
# CUSTOMER: MY BANK ACCOUNTS
# =====================================================

@main.route("/accounts")
@customer_required
def accounts():

    customer_accounts = db.session.scalars(
        select(BankAccount)
        .where(BankAccount.user_id == current_user.id)
        .order_by(BankAccount.created_at.desc())
    ).all()

    return render_template(
        "customer/accounts.html",
        accounts=customer_accounts
    )
# =====================================================
# CUSTOMER: BANK-TO-BANK ACCOUNT TRANSFERS
# =====================================================

@main.route("/bank-transfers", methods=["GET", "POST"])
@customer_required
def bank_transfers():

    # Load only the customer's own active accounts.
    customer_accounts = db.session.scalars(
        select(BankAccount)
        .where(
            BankAccount.user_id == current_user.id,
            BankAccount.status == "ACTIVE"
        )
        .order_by(BankAccount.created_at.desc())
    ).all()

    if request.method == "POST":

        # Validate source account selection.
        try:
            source_account_id = int(
                request.form.get("source_account_id", "")
            )
        except (ValueError, TypeError):
            flash("Please select a valid source account.", "danger")
            return redirect(url_for("main.bank_transfers"))

        # Validate recipient account number.
        recipient_number = (
            request.form.get("recipient_account_number", "").strip()
        )

        if not recipient_number:
            flash("Enter the recipient's account number.", "danger")
            return redirect(url_for("main.bank_transfers"))

        # Validate transfer amount.
        amount_input = request.form.get("amount", "").strip()

        try:
            amount = Decimal(amount_input)

            if (
                not amount.is_finite()
                or amount <= Decimal("0.00")
                or amount != amount.quantize(Decimal("0.01"))
            ):
                raise InvalidOperation

        except (InvalidOperation, ValueError):
            flash(
                "Enter a valid amount with a maximum of two decimal places.",
                "danger"
            )
            return redirect(url_for("main.bank_transfers"))

        # Find the source account belonging to this customer.
        source_account = db.session.scalar(
            select(BankAccount).where(
                BankAccount.id == source_account_id,
                BankAccount.user_id == current_user.id
            )
        )

        if not source_account:
            flash("The selected source account was not found.", "danger")
            return redirect(url_for("main.bank_transfers"))

        # Find the recipient account by its account number.
        recipient_id = db.session.scalar(
            select(BankAccount.id).where(
                BankAccount.account_number == recipient_number
            )
        )

        if recipient_id is None:
            flash(
                "The recipient account number could not be found.",
                "danger"
            )
            return redirect(url_for("main.bank_transfers"))

        if source_account.id == recipient_id:
            flash(
                "You cannot transfer money to the same account.",
                "danger"
            )
            return redirect(url_for("main.bank_transfers"))

        # Lock both account records in consistent ID order.
        # This helps prevent concurrent transfers from using
        # an outdated balance.
        try:
            locked_accounts = db.session.scalars(
                select(BankAccount)
                .where(
                    BankAccount.id.in_([
                        source_account.id,
                        recipient_id
                    ])
                )
                .order_by(BankAccount.id)
                .with_for_update()
            ).all()

            accounts_by_id = {
                account.id: account
                for account in locked_accounts
            }

            source_account = accounts_by_id.get(source_account.id)
            recipient_account = accounts_by_id.get(recipient_id)

            # Recheck account ownership and status after locking.
            if (
                not source_account
                or source_account.user_id != current_user.id
                or (source_account.status or "").upper() != "ACTIVE"
            ):
                raise ValueError(
                    "Your source account is unavailable."
                )

            if (
                not recipient_account
                or recipient_account.account_number != recipient_number
                or (recipient_account.status or "").upper() != "ACTIVE"
            ):
                raise ValueError(
                    "The recipient account is unavailable or inactive."
                )

            if source_account.id == recipient_account.id:
                raise ValueError(
                    "You cannot transfer money to the same account."
                )

            # Check available balance.
            source_balance = (
                source_account.balance or Decimal("0.00")
            )

            recipient_balance = (
                recipient_account.balance or Decimal("0.00")
            )

            if source_balance < amount:
                raise ValueError(
                    "Insufficient funds in your selected account."
                )

            # Update both account balances.
            source_account.balance = source_balance - amount

            recipient_account.balance = recipient_balance + amount

            # Generate a unique transfer reference.
            reference = "MQT" + secrets.token_hex(8).upper()

            # Record one transaction linked to both accounts.
            transaction = Transaction(
                reference=reference,
                sender_account_id=source_account.id,
                recipient_account_id=recipient_account.id,
                transaction_type="BANK_TRANSFER",
                amount=amount,
                status="COMPLETED",
                description=(
                    f"Simulated bank transfer from "
                    f"{source_account.account_number} to "
                    f"{recipient_account.account_number}."
                )
            )

            db.session.add(transaction)

            # Save both balance changes and the transaction together.
            db.session.commit()

            flash(
                f"Transfer successful! KES {amount:,.2f} "
                f"sent to account {recipient_account.account_number}. "
                f"Reference: {reference}",
                "success"
            )

            return redirect(url_for("main.bank_transfers"))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")

        except Exception:
            db.session.rollback()

            current_app.logger.exception(
                "Bank-to-bank transfer failed."
            )

            flash(
                "The transfer could not be completed. "
                "No changes were saved.",
                "danger"
            )

        return redirect(url_for("main.bank_transfers"))

    return render_template(
        "customer/bank_transfers.html",
        accounts=customer_accounts
    )

# =====================================================
# CUSTOMER: APPLY FOR PERSONAL OR JOINT ACCOUNT
# =====================================================

@main.route("/accounts/apply", methods=["GET", "POST"])
@customer_required
def apply_account():

    form = AccountApplicationForm()

    if form.validate_on_submit():

        account_type = form.account_type.data.lower()

        account_ownership = form.account_ownership.data.lower()

        # =================================================
        # VALIDATE ACCOUNT TYPE
        # =================================================

        minimum_deposit = ACCOUNT_MINIMUM_DEPOSITS.get(
            account_type
        )

        if minimum_deposit is None:

            flash(
                "Invalid account type selected.",
                "danger"
            )

            return render_template(
                "customer/apply_account.html",
                form=form
            )

        # =================================================
        # PREPARE JOINT ACCOUNT INFORMATION
        # =================================================

        joint_members = []
        approval_rule = None

        if account_ownership == "joint":

            approval_rule = (
                form.approval_rule.data or ""
            ).upper()

            if approval_rule not in ["ONE", "TWO", "ALL"]:

                flash(
                    "Invalid joint account approval rule.",
                    "danger"
                )

                return render_template(
                    "customer/apply_account.html",
                    form=form
                )

            # Read member information
            raw_members = (
                form.joint_member_details.data or ""
            ).strip()

            if not raw_members:

                flash(
                    "Please enter at least one additional "
                    "account holder.",
                    "danger"
                )

                return render_template(
                    "customer/apply_account.html",
                    form=form
                )

            # Split into individual member records
            member_lines = [
                line.strip()
                for line in raw_members.splitlines()
                if line.strip()
            ]

            # TWO requires at least two additional members
            if approval_rule == "TWO" and len(member_lines) < 2:

                flash(
                    "Your selected approval rule requires "
                    "at least two additional account holders.",
                    "danger"
                )

                return render_template(
                    "customer/apply_account.html",
                    form=form
                )

            seen_emails = set()
            seen_ids = set()
            seen_phones = set()

            # =================================================
            # PROCESS EACH ADDITIONAL MEMBER
            # =================================================

            for line_number, line in enumerate(
                member_lines,
                start=1
            ):

                parts = [
                    item.strip()
                    for item in line.split("|")
                ]

                if len(parts) != 4:

                    flash(
                        f"Member entry {line_number} is "
                        "incorrect. Enter full name, National ID, "
                        "phone number and email separated by |.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                full_name, national_id, phone, email = parts

                full_name = full_name.strip()

                national_id = national_id.strip()

                email = email.lower().strip()

                normalized_phone = re.sub(
                    r"[\s-]",
                    "",
                    phone
                )

                # =============================================
                # VALIDATE REQUIRED INFORMATION
                # =============================================

                if not all([
                    full_name,
                    national_id,
                    normalized_phone,
                    email
                ]):

                    flash(
                        f"All fields are required for "
                        f"member {line_number}.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                # Validate name
                if len(full_name) > 150:

                    flash(
                        f"Member {line_number} has an invalid "
                        "full name.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                # Validate National ID
                if not re.fullmatch(
                    r"\d{5,12}",
                    national_id
                ):

                    flash(
                        f"Member {line_number} has an invalid "
                        "National ID.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                # Validate Kenyan phone number
                if not re.fullmatch(
                    r"(?:\+254|0)\d{9}",
                    normalized_phone
                ):

                    flash(
                        f"Member {line_number} has an invalid "
                        "Kenyan phone number.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                # Validate email
                if not re.fullmatch(
                    r"[^@\s]+@[^@\s]+\.[^@\s]+",
                    email
                ):

                    flash(
                        f"Member {line_number} has an invalid "
                        "email address.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                # =============================================
                # PREVENT DUPLICATE MEMBERS
                # =============================================

                if email in seen_emails:

                    flash(
                        "Duplicate email addresses were entered.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                if national_id in seen_ids:

                    flash(
                        "Duplicate National ID numbers were entered.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                if normalized_phone in seen_phones:

                    flash(
                        "Duplicate phone numbers were entered.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                seen_emails.add(email)
                seen_ids.add(national_id)
                seen_phones.add(normalized_phone)

                # Applicant cannot invite themselves
                if email == current_user.email.lower():

                    flash(
                        "You cannot add yourself as an "
                        "additional account holder.",
                        "danger"
                    )

                    return render_template(
                        "customer/apply_account.html",
                        form=form
                    )

                # =============================================
                # CHECK EXISTING REGISTERED CUSTOMER
                # =============================================

                invited_user = db.session.scalar(
                    select(User).where(
                        func.lower(User.email) == email
                    )
                )

                if invited_user is not None:

                    if invited_user.role.lower() != "customer":

                        flash(
                            f"{email} does not belong to "
                            "a customer account.",
                            "danger"
                        )

                        return render_template(
                            "customer/apply_account.html",
                            form=form
                        )

                    if not invited_user.is_active:

                        flash(
                            f"The customer account associated "
                            f"with {email} is inactive.",
                            "danger"
                        )

                        return render_template(
                            "customer/apply_account.html",
                            form=form
                        )

                    profile = invited_user.profile

                    if profile is None:

                        flash(
                            f"The customer associated with "
                            f"{email} must complete their "
                            "profile before being invited.",
                            "danger"
                        )

                        return render_template(
                            "customer/apply_account.html",
                            form=form
                        )

                    # Compare submitted details against
                    # the registered customer's profile.
                    if (
                        profile.full_name.strip().lower()
                        != full_name.lower()
                        or profile.national_id
                        != national_id
                        or re.sub(
                            r"[\s-]",
                            "",
                            profile.phone or ""
                        ) != normalized_phone
                    ):

                        flash(
                            f"The supplied personal details "
                            f"for {email} do not match the "
                            "registered customer profile.",
                            "danger"
                        )

                        return render_template(
                            "customer/apply_account.html",
                            form=form
                        )

                    registration_status = "REGISTERED"

                else:

                    # =========================================
                    # NEW UNREGISTERED APPLICANT
                    # =========================================

                    # Check whether National ID already
                    # belongs to another registered customer.
                    existing_id = db.session.scalar(
                        select(CustomerProfile).where(
                            CustomerProfile.national_id
                            == national_id
                        )
                    )

                    if existing_id:

                        flash(
                            f"National ID for member "
                            f"{line_number} is already registered.",
                            "danger"
                        )

                        return render_template(
                            "customer/apply_account.html",
                            form=form
                        )

                    # Check whether phone is already registered.
                    existing_phone = db.session.scalar(
                        select(CustomerProfile).where(
                            CustomerProfile.phone
                            == normalized_phone
                        )
                    )

                    if existing_phone:

                        flash(
                            f"Phone number for member "
                            f"{line_number} is already registered.",
                            "danger"
                        )

                        return render_template(
                            "customer/apply_account.html",
                            form=form
                        )

                    registration_status = (
                        "PENDING_REGISTRATION"
                    )

                    invited_user = None

                # Save member information temporarily
                joint_members.append({

                    "user": invited_user,

                    "name": full_name,

                    "national_id": national_id,

                    "phone": normalized_phone,

                    "email": email,

                    "registration_status": registration_status

                })

        elif account_ownership != "personal":

            flash(
                "Invalid account ownership selection.",
                "danger"
            )

            return redirect(
                url_for("main.apply_account")
            )

        # =================================================
        # CREATE BANK ACCOUNT
        # =================================================

        account_number = generate_account_number()

        new_account = BankAccount(

            account_number=account_number,

            user_id=current_user.id,

            account_type=account_type,

            balance=Decimal("0.00"),

            minimum_opening_deposit=minimum_deposit,

            opening_deposit_received=False,

            status="PENDING"

        )

        try:

            db.session.add(new_account)

            db.session.flush()

            # =================================================
            # CREATE JOINT ACCOUNT
            # =================================================

            if account_ownership == "joint":

                joint_record = JointAccount(

                    account_id=new_account.id,

                    approval_rule=approval_rule

                )

                db.session.add(joint_record)

                db.session.flush()

                # =============================================
                # CREATE ALL ADDITIONAL MEMBERS
                # =============================================

                for member_data in joint_members:

                    member = JointAccountMember(

                        joint_account_id=joint_record.id,

                        user_id=(
                            member_data["user"].id
                            if member_data["user"]
                            else None
                        ),

                        invited_by_user_id=current_user.id,

                        applicant_name=member_data["name"],

                        applicant_national_id=(
                            member_data["national_id"]
                        ),

                        applicant_phone=(
                            member_data["phone"]
                        ),

                        applicant_email=(
                            member_data["email"]
                        ),

                        registration_status=(
                            member_data["registration_status"]
                        ),

                        status="INVITED"

                    )

                    db.session.add(member)

            # =================================================
            # SAVE APPLICATION
            # =================================================

            db.session.commit()

            account_description = (
                "joint"
                if account_ownership == "joint"
                else "personal"
            )

            flash(
                f"Your {account_description} "
                f"{account_type.title()} account application "
                f"has been created successfully. "
                f"Please complete the mandatory opening deposit "
                f"of KES {minimum_deposit:,.2f}.",
                "info"
            )

            return redirect(
                url_for(
                    "main.opening_deposit",
                    account_id=new_account.id
                )
            )

        except Exception:

            db.session.rollback()

            current_app.logger.exception(
                "Account application creation failed."
            )

            flash(
                "Your account application could not be completed. "
                "Please try again.",
                "danger"
            )

    return render_template(
        "customer/apply_account.html",
        form=form
    )

# =====================================================
# CUSTOMER: OPENING DEPOSIT PAGE
# =====================================================

@main.route(
    "/accounts/<int:account_id>/opening-deposit",
    methods=["GET"]
)
@customer_required
def opening_deposit(account_id):

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if account is None:
        abort(404)

    return render_template(
        "customer/opening_deposit.html",
        account=account
    )

# =====================================================
# CUSTOMER: MAKE SIMULATED OPENING DEPOSIT
# =====================================================

@main.route(
    "/accounts/<int:account_id>/opening-deposit",
    methods=["POST"]
)
@customer_required
def make_opening_deposit(account_id):

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if account is None:
        abort(404)

    if account.status != "PENDING":

        flash(
            "This account is not eligible for an opening deposit.",
            "warning"
        )

        return redirect(url_for("main.accounts"))

    if account.opening_deposit_received:

        flash(
            "The opening deposit requirement has already been met.",
            "info"
        )

        return redirect(url_for("main.accounts"))

    # =================================================
    # VALIDATE DEPOSIT AMOUNT
    # =================================================

    raw_amount = request.form.get("amount", "").strip()

    try:

        amount = Decimal(raw_amount)

        if (
            not amount.is_finite()
            or amount <= Decimal("0.00")
            or amount != amount.quantize(Decimal("0.01"))
        ):
            raise InvalidOperation

    except (InvalidOperation, ValueError):

        flash(
            "Enter a valid deposit amount with no more than "
            "two decimal places.",
            "danger"
        )

        return redirect(url_for("main.accounts"))

    # =================================================
    # PROCESS OPENING DEPOSIT
    # =================================================

    try:

        account.balance = (
            account.balance or Decimal("0.00")
        ) + amount

        transaction = Transaction(
            reference="MQD" + secrets.token_hex(8).upper(),
            sender_account_id=None,
            recipient_account_id=account.id,
            transaction_type="DEPOSIT",
            amount=amount,
            status="COMPLETED",
            description="Simulated account opening deposit."
        )

        db.session.add(transaction)

        # =============================================
        # CHECK MINIMUM OPENING DEPOSIT
        # =============================================

        if account.balance >= account.minimum_opening_deposit:

            account.opening_deposit_received = True

            # AUTOMATIC ACCOUNT ACTIVATION
            account.status = "ACTIVE"

            notification_message = (
                f"Congratulations! Your opening deposit "
                f"requirement has been met. Your account "
                f"{account.account_number} is now ACTIVE "
                f"and ready for use."
            )

        else:

            remaining_amount = (
                account.minimum_opening_deposit - account.balance
            )

            notification_message = (
                f"Your simulated opening deposit of "
                f"KES {amount:,.2f} was recorded successfully. "
                f"You need another KES "
                f"{remaining_amount:,.2f} to activate your account."
            )

        # =============================================
        # CUSTOMER NOTIFICATION
        # =============================================

        notification = Notification(
            user_id=current_user.id,
            message=notification_message
        )

        db.session.add(notification)

        # =============================================
        # SAVE TRANSACTION AND ACCOUNT CHANGES
        # =============================================

        db.session.commit()

        if account.opening_deposit_received:

            flash(
                "Congratulations! Your minimum opening deposit "
                "has been received. Your account is now ACTIVE "
                "and ready for use.",
                "success"
            )

        else:

            flash(
                "Deposit recorded successfully. You still need "
                "to complete your minimum opening deposit.",
                "info"
            )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Opening deposit processing failed."
        )

        flash(
            "The simulated deposit could not be processed.",
            "danger"
        )

    return redirect(url_for("main.accounts"))

# =====================================================
# CUSTOMER: INDIVIDUAL ACCOUNT DETAILS
# =====================================================

@main.route("/accounts/<int:account_id>")
@customer_required
def account_details(account_id):

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if not account:
        flash(
            "The requested account could not be found.",
            "danger"
        )
        return redirect(url_for("main.accounts"))

    closure_request = db.session.scalar(
        select(AccountClosureRequest)
        .where(
            AccountClosureRequest.account_id == account.id,
            AccountClosureRequest.user_id == current_user.id
        )
        .order_by(AccountClosureRequest.requested_at.desc())
        .limit(1)
    )

    return render_template(
        "customer/account_details.html",
        account=account,
        closure_request=closure_request
    )

# =====================================================
# CUSTOMER: ACCOUNT CLOSURE REQUEST
# =====================================================

@main.route(
    "/accounts/<int:account_id>/closure-request",
    methods=["GET", "POST"]
)
@customer_required
def request_account_closure(account_id):

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if not account:
        flash(
            "The requested account could not be found.",
            "danger"
        )
        return redirect(url_for("main.accounts"))

    # Only active accounts can request closure.
    if account.status.upper() != "ACTIVE":
        flash(
            "Only active accounts can be submitted for closure.",
            "warning"
        )
        return redirect(
            url_for(
                "main.account_details",
                account_id=account.id
            )
        )

    # Ordinary closure does not support joint accounts.
    if account.joint_account is not None:
        flash(
            "Joint accounts require a separate joint-account "
            "closure process.",
            "warning"
        )
        return redirect(
            url_for(
                "main.account_details",
                account_id=account.id
            )
        )

    # Prevent multiple pending requests.
    existing_request = db.session.scalar(
        select(AccountClosureRequest).where(
            AccountClosureRequest.account_id == account.id,
            AccountClosureRequest.status == "PENDING"
        )
    )

    if existing_request:
        flash(
            "A closure request for this account is already pending.",
            "info"
        )
        return redirect(
            url_for(
                "main.account_details",
                account_id=account.id
            )
        )

    if request.method == "POST":

        reason = (request.form.get("reason") or "").strip()

        if len(reason) < 10:
            flash(
                "Please provide a closure reason of at least "
                "10 characters.",
                "danger"
            )

        elif len(reason) > 1000:
            flash(
                "Your closure reason cannot exceed 1,000 characters.",
                "danger"
            )

        elif account.balance != Decimal("0.00"):
            flash(
                "Your account balance must be zero before "
                "submitting a closure request. Please transfer "
                "your remaining funds first.",
                "warning"
            )

        else:

            # Check outstanding loan obligations.
            outstanding_loan = db.session.scalar(
                select(Loan.id).where(
                    Loan.account_id == account.id,
                    Loan.outstanding_balance > Decimal("0.00")
                ).limit(1)
            )

            # Check outstanding card obligations.
            outstanding_card = db.session.scalar(
                select(BankCard.id).where(
                    BankCard.account_id == account.id,
                    BankCard.outstanding_balance > Decimal("0.00")
                ).limit(1)
            )

            if outstanding_loan:
                flash(
                    "This account has an outstanding loan obligation. "
                    "Resolve it before requesting closure.",
                    "warning"
                )

            elif outstanding_card:
                flash(
                    "This account has an outstanding card balance. "
                    "Resolve it before requesting closure.",
                    "warning"
                )

            else:

                closure_request = AccountClosureRequest(
                    account_id=account.id,
                    user_id=current_user.id,
                    reason=reason,
                    status="PENDING"
                )

                try:
                    db.session.add(closure_request)
                    db.session.commit()

                    flash(
                        "Your account closure request has been "
                        "submitted for administrator review.",
                        "success"
                    )

                    return redirect(
                        url_for(
                            "main.account_details",
                            account_id=account.id
                        )
                    )

                except Exception:
                    db.session.rollback()

                    current_app.logger.exception(
                        "Account closure request submission failed."
                    )

                    flash(
                        "Unable to submit your closure request. "
                        "Please try again.",
                        "danger"
                    )

    return render_template(
        "customer/account_closure_request.html",
        account=account
    )
# =====================================================
# ADMIN: ACCOUNT CLOSURE MANAGEMENT
# =====================================================

@main.route("/admin/account-closures", methods=["GET"])
@admin_required
def admin_account_closures():

    closure_requests = db.session.scalars(
        select(AccountClosureRequest).order_by(
            AccountClosureRequest.requested_at.desc()
        )
    ).all()

    pending_count = sum(
        1 for item in closure_requests
        if (item.status or "").upper() == "PENDING"
    )

    return render_template(
        "admin/account_closures.html",
        closure_requests=closure_requests,
        pending_count=pending_count
    )


@main.route(
    "/admin/account-closures/<int:request_id>",
    methods=["GET", "POST"]
)
@admin_required
def admin_account_closure_detail(request_id):

    closure_request = db.session.get(
        AccountClosureRequest,
        request_id
    )

    if closure_request is None:
        flash("Account closure request not found.", "danger")
        return redirect(url_for("main.admin_account_closures"))

    account = closure_request.account
    customer = closure_request.customer
    profile = customer.profile

    if account is None or customer is None or profile is None:
        flash(
            "The closure request has incomplete customer or account information.",
            "danger"
        )
        return redirect(url_for("main.admin_account_closures"))

    # Check outstanding loans.
    outstanding_loan = db.session.scalar(
        select(Loan.id).where(
            Loan.account_id == account.id,
            Loan.outstanding_balance > Decimal("0.00")
        ).limit(1)
    ) is not None

    # Check outstanding cards.
    outstanding_card = db.session.scalar(
        select(BankCard.id).where(
            BankCard.account_id == account.id,
            BankCard.outstanding_balance > Decimal("0.00")
        ).limit(1)
    ) is not None

    if request.method == "POST":

        if (closure_request.status or "").upper() != "PENDING":
            flash(
                "This closure request has already been reviewed.",
                "warning"
            )
            return redirect(
                url_for(
                    "main.admin_account_closure_detail",
                    request_id=closure_request.id
                )
            )

        decision = request.form.get("decision", "").strip().upper()
        admin_comment = request.form.get(
            "admin_comment", ""
        ).strip()

        if decision not in ["APPROVE", "REJECT"]:
            flash("Invalid closure decision.", "danger")

        elif len(admin_comment) < 5 or len(admin_comment) > 1000:
            flash(
                "Enter an administrator comment between 5 and 1000 characters.",
                "danger"
            )

        else:

            # Recheck all closure conditions before approval.
            if decision == "APPROVE":

                blockers = []

                if (account.status or "").upper() != "ACTIVE":
                    blockers.append("The account is not active.")

                if (account.balance or Decimal("0.00")) != Decimal("0.00"):
                    blockers.append("The account balance is not zero.")

                if outstanding_loan:
                    blockers.append("The account has an outstanding loan.")

                if outstanding_card:
                    blockers.append("The account has an outstanding card balance.")

                if account.joint_account is not None:
                    blockers.append("Joint accounts cannot be closed through this request.")

                if blockers:
                    flash(
                        "Closure approval blocked: " + " ".join(blockers),
                        "danger"
                    )

                    return render_template(
                        "admin/account_closure_detail.html",
                        profile=profile,
                        customer=customer,
                        account=account,
                        closure_request=closure_request,
                        outstanding_loan=outstanding_loan,
                        outstanding_card=outstanding_card
                    )

            try:

                if decision == "APPROVE":
                    account.status = "CLOSED"
                    closure_request.status = "APPROVED"
                    audit_action = "CLOSURE_APPROVED"

                else:
                    closure_request.status = "REJECTED"
                    audit_action = "CLOSURE_REJECTED"

                closure_request.admin_comment = admin_comment
                closure_request.reviewed_by = current_user.id
                closure_request.reviewed_at = datetime.utcnow()

                audit = AccountAuditLog(
                    account_id=account.id,
                    admin_user_id=current_user.id,
                    action=audit_action,
                    reason=(
                        f"Account closure request #{closure_request.id}. "
                        f"Decision: {decision}. "
                        f"Administrator comment: {admin_comment}"
                    )
                )

                db.session.add(audit)
                db.session.commit()

                flash(
                    "Account closure request approved and account closed."
                    if decision == "APPROVE"
                    else "Account closure request rejected.",
                    "success"
                )

                return redirect(
                    url_for("main.admin_account_closures")
                )

            except Exception:

                db.session.rollback()

                current_app.logger.exception(
                    "Account closure review failed."
                )

                flash(
                    "Unable to process this closure request. Please try again.",
                    "danger"
                )

    return render_template(
        "admin/account_closure_detail.html",
        profile=profile,
        customer=customer,
        account=account,
        closure_request=closure_request,
        outstanding_loan=outstanding_loan,
        outstanding_card=outstanding_card
    )

# =====================================================
# CUSTOMER: SIMULATED DEPOSITS AND WITHDRAWALS
# =====================================================

def process_customer_transaction(account_id, transaction_type):

    # 1. VERIFY ACCOUNT OWNERSHIP
    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if account is None:
        abort(404)

    # 2. ONLY ACTIVE ACCOUNTS CAN TRANSACT
    if (account.status or "").upper() != "ACTIVE":

        flash(
            "Transactions are only permitted on active accounts.",
            "danger"
        )

        return redirect(url_for("main.accounts"))

    # 3. GET AND VALIDATE AMOUNT
    raw_amount = request.form.get("amount", "").strip()

    try:

        amount = Decimal(raw_amount)

        if not amount.is_finite():
            raise InvalidOperation

        if amount <= Decimal("0.00"):
            raise InvalidOperation

        if amount != amount.quantize(Decimal("0.01")):
            raise InvalidOperation

        amount = amount.quantize(Decimal("0.01"))

    except (InvalidOperation, ValueError):

        flash(
            "Enter a valid amount greater than zero, "
            "with no more than two decimal places.",
            "danger"
        )

        return redirect(
            url_for(
                "main.account_details",
                account_id=account.id
            )
        )

    current_balance = (
        account.balance or Decimal("0.00")
    )
    # 4. PROCESS DEPOSIT
    if transaction_type == "DEPOSIT":

        transaction_reference = (
            "MQD" + secrets.token_hex(8).upper()
        )

        # Deposits ABOVE KES 1,000,000 require review.
        if amount > Decimal("1000000.00"):

            transaction = Transaction(
                reference=transaction_reference,
                sender_account_id=None,
                recipient_account_id=account.id,
                transaction_type="DEPOSIT",
                amount=amount,
                status="UNDER_REVIEW",
                description=(
                    "Large simulated customer deposit awaiting "
                    "administrator verification."
                )
            )

            review = TransactionReview(
                transaction=transaction,
                user_id=current_user.id,
                status="PENDING"
            )

            success_message = (
                f"Your deposit of KES {amount:,.2f} has been "
                "submitted for verification. The funds are not "
                "yet available in your account."
            )

        else:

            # Normal deposits are credited immediately.
            account.balance = current_balance + amount

            transaction = Transaction(
                reference=transaction_reference,
                sender_account_id=None,
                recipient_account_id=account.id,
                transaction_type="DEPOSIT",
                amount=amount,
                status="COMPLETED",
                description="Simulated customer deposit."
            )

            success_message = (
                f"Deposit of KES {amount:,.2f} completed successfully."
            )

    # 5. PROCESS WITHDRAWAL
    elif transaction_type == "WITHDRAWAL":

        if amount > current_balance:

            flash(
                "Insufficient funds. Your available balance is "
                f"KES {current_balance:,.2f}.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.account_details",
                    account_id=account.id
                )
            )

        # SAVINGS ACCOUNTS: ONE WITHDRAWAL PER KENYAN CALENDAR MONTH
        if (account.account_type or "").lower() == "savings":

            # Get the current time in Kenya.
            kenya_now = datetime.now(
                ZoneInfo("Africa/Nairobi")
            )

            # Beginning of the current Kenyan calendar month.
            month_start_local = kenya_now.replace(
                day=1,
                hour=0,
                minute=0,
                second=0,
                microsecond=0
            )

            # Beginning of the next Kenyan calendar month.
            if kenya_now.month == 12:

                next_month_local = month_start_local.replace(
                    year=kenya_now.year + 1,
                    month=1
                )

            else:

                next_month_local = month_start_local.replace(
                    month=kenya_now.month + 1
                )

            # Convert Kenyan boundaries to UTC.
            # Remove timezone information because created_at
            # is stored as a naive UTC datetime.
            month_start_utc = (
                month_start_local
                .astimezone(timezone.utc)
                .replace(tzinfo=None)
            )

            next_month_utc = (
                next_month_local
                .astimezone(timezone.utc)
                .replace(tzinfo=None)
            )

            previous_withdrawal = db.session.scalar(
                select(Transaction.id)
                .where(
                    Transaction.sender_account_id == account.id,
                    Transaction.transaction_type == "WITHDRAWAL",
                    Transaction.status == "COMPLETED",
                    Transaction.created_at >= month_start_utc,
                    Transaction.created_at < next_month_utc
                )
                .limit(1)
            )

            if previous_withdrawal:

                flash(
                    "Your savings account allows only one "
                    "successful withdrawal per calendar month. "
                    "You have already used this month's withdrawal.",
                    "warning"
                )

                return redirect(
                    url_for(
                        "main.account_details",
                        account_id=account.id
                    )
                )

        # DEDUCT THE MONEY
        account.balance = current_balance - amount

        transaction = Transaction(
            reference="MQW" + secrets.token_hex(8).upper(),
            sender_account_id=account.id,
            recipient_account_id=None,
            transaction_type="WITHDRAWAL",
            amount=amount,
            status="COMPLETED",
            description="Simulated customer withdrawal."
        )

        success_message = (
            f"Withdrawal of KES {amount:,.2f} completed successfully."
        )

    else:

        abort(400)

    # 6. CREATE CUSTOMER NOTIFICATION

    if (
        transaction_type == "DEPOSIT"
        and amount > Decimal("1000000.00")
    ):

        notification_message = (
            f"Your deposit of KES {amount:,.2f} "
            f"(Reference: {transaction.reference}) "
            "is awaiting administrator verification. "
            "The funds are not yet available."
        )

    else:

        notification_message = (
            f"{transaction_type.title()} of KES "
            f"{amount:,.2f} was successfully processed for "
            f"account {account.account_number}."
        )

    notification = Notification(
        user_id=current_user.id,
        message=notification_message
    )

    try:

        # 7. SAVE BALANCE, TRANSACTION AND NOTIFICATION TOGETHER

        db.session.add(transaction)

        # Large deposits require administrator review.
        if (
            transaction_type == "DEPOSIT"
            and amount > Decimal("1000000.00")
        ):

            db.session.add(review)

            # Notify all administrators.
            administrators = db.session.scalars(
                select(User).where(User.role == "admin")
            ).all()

            for administrator in administrators:

                admin_notification = Notification(
                    user_id=administrator.id,
                    message=(
                        f"Large incoming deposit awaiting review. "
                        f"Amount: KES {amount:,.2f}. "
                        f"Reference: {transaction.reference}."
                    )
                )

                db.session.add(admin_notification)

        db.session.add(notification)

        db.session.commit()

        flash(
            success_message,
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Customer transaction processing failed."
        )

        flash(
            "Transaction failed. No changes were saved.",
            "danger"
        )

    return redirect(
        url_for(
            "main.account_details",
            account_id=account.id
        )
    )
# =====================================================
# CUSTOMER: DEPOSIT MONEY
# =====================================================

@main.route(
    "/accounts/<int:account_id>/deposit",
    methods=["POST"]
)
@customer_required
def customer_deposit(account_id):

    return process_customer_transaction(
        account_id,
        "DEPOSIT"
    )


# =====================================================
# CUSTOMER: WITHDRAW MONEY
# =====================================================

@main.route(
    "/accounts/<int:account_id>/withdraw",
    methods=["POST"]
)
@customer_required
def customer_withdraw(account_id):

    return process_customer_transaction(
        account_id,
        "WITHDRAWAL"
    )


# =====================================================
# ADMINISTRATOR DASHBOARD
# =====================================================

@main.route("/admin")
@admin_required
def admin_dashboard():

    total_customers = db.session.scalar(
        select(func.count(User.id))
        .where(User.role == "customer")
    ) or 0

    total_accounts = db.session.scalar(
        select(func.count(BankAccount.id))
    ) or 0

    active_accounts = db.session.scalar(
        select(func.count(BankAccount.id))
        .where(BankAccount.status == "ACTIVE")
    ) or 0

    pending_accounts = db.session.scalar(
        select(func.count(BankAccount.id))
        .where(
            BankAccount.status.in_([
                "PENDING",
                "AWAITING_APPROVAL"
            ])
        )
    ) or 0

    total_transactions = db.session.scalar(
        select(func.count(Transaction.id))
    ) or 0

    pending_loans = db.session.scalar(
        select(func.count(Loan.id))
        .where(Loan.status == "PENDING")
    ) or 0

    open_support_tickets = db.session.scalar(
        select(func.count(SupportTicket.id))
        .where(SupportTicket.status == "OPEN")
    ) or 0

    recent_transactions = db.session.scalars(
        select(Transaction)
        .order_by(Transaction.created_at.desc())
        .limit(8)
    ).all()

    recent_customers = db.session.scalars(
        select(User)
        .where(User.role == "customer")
        .order_by(User.created_at.desc())
        .limit(8)
    ).all()

    return render_template(
        "admin/dashboard.html",
        total_customers=total_customers,
        total_accounts=total_accounts,
        active_accounts=active_accounts,
        pending_accounts=pending_accounts,
        total_transactions=total_transactions,
        pending_loans=pending_loans,
        open_support_tickets=open_support_tickets,
        recent_transactions=recent_transactions,
        recent_customers=recent_customers
    )


# =====================================================
# ADMIN: LOAN MANAGEMENT
# =====================================================

@main.route("/admin/loans")
@admin_required
def admin_loans():

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()

    query = select(Loan)

    if search.isdigit():

        query = query.where(
            Loan.id == int(search)
        )

    if status:

        query = query.where(
            Loan.status == status
        )

    loans = db.session.scalars(
        query.order_by(Loan.application_date.desc())
    ).all()

    # CUSTOMER AND ACCOUNT INFORMATION
    loan_details = {}

    for loan in loans:

        customer = db.session.get(
            User,
            loan.user_id
        )

        account = db.session.get(
            BankAccount,
            loan.account_id
        )

        customer_name = (
            customer.profile.full_name
            if customer and customer.profile
            else "Profile unavailable"
        )

        account_number = (
            account.account_number
            if account
            else "Account unavailable"
        )

        # DETERMINE REPAYMENT STATUS
        if loan.status == "PENDING":

            repayment_status = "Not Disbursed"

        elif loan.status == "REJECTED":

            repayment_status = "Not Applicable"

        elif loan.status == "COMPLETED":

            repayment_status = "Fully Repaid"

        else:

            principal = Decimal(loan.principal or 0)

            interest_rate = Decimal(
                loan.interest_rate or 0
            )

            original_repayment = (
                principal +
                (principal * interest_rate / Decimal("100"))
            ).quantize(Decimal("0.01"))

            outstanding = Decimal(
                loan.outstanding_balance or 0
            )

            if outstanding <= Decimal("0.00"):

                repayment_status = "Fully Repaid"

            elif outstanding < original_repayment:

                repayment_status = "Partially Repaid"

            else:

                repayment_status = "Not Started"

        loan_details[loan.id] = {
            "customer_name": customer_name,
            "account_number": account_number,
            "repayment_status": repayment_status
        }

    return render_template(
        "admin/loans.html",
        loans=loans,
        loan_details=loan_details,
        search=search,
        selected_status=status
    )
# =====================================================
# ADMIN: APPROVE LOAN AND DISBURSE FUNDS
# =====================================================

@main.route(
    "/admin/loans/<int:loan_id>/approve",
    methods=["POST"]
)
@admin_required
def approve_loan(loan_id):

    loan = db.session.get(Loan, loan_id)

    if loan is None:
        abort(404)

    if loan.status != "PENDING":

        flash(
            "This loan application has already been processed.",
            "warning"
        )

        return redirect(url_for("main.admin_loans"))

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == loan.account_id,
            BankAccount.user_id == loan.user_id,
            BankAccount.status == "ACTIVE"
        )
    )

    if account is None:

        flash(
            "The customer's linked account is unavailable or inactive.",
            "danger"
        )

        return redirect(url_for("main.admin_loans"))

    try:

        principal = Decimal(loan.principal).quantize(
            Decimal("0.01")
        )

        interest_rate = Decimal(loan.interest_rate)

        interest = (
            principal * interest_rate / Decimal("100")
        ).quantize(Decimal("0.01"))

        total_repayment = principal + interest

        current_balance = (
            account.balance or Decimal("0.00")
        )

        account.balance = current_balance + principal

        loan.outstanding_balance = total_repayment
        loan.status = "APPROVED"

        transaction = Transaction(
            reference="MQL" + secrets.token_hex(8).upper(),
            sender_account_id=None,
            recipient_account_id=account.id,
            transaction_type="LOAN_DISBURSEMENT",
            amount=principal,
            status="COMPLETED",
            description=(
                f"Simulated loan disbursement for loan #{loan.id}."
            )
        )

        db.session.add(transaction)

        notification = Notification(
            user_id=loan.user_id,
            message=(
                f"Your simulated loan #{loan.id} has been approved. "
                f"KES {principal:,.2f} has been credited to your "
                f"bank account. Interest: KES {interest:,.2f}. "
                f"Total repayment obligation: "
                f"KES {total_repayment:,.2f}."
            )
        )

        db.session.add(notification)

        db.session.commit()

        flash(
            f"Loan #{loan.id} approved successfully. "
            f"KES {principal:,.2f} credited to the customer's account.",
            "success"
        )

    except Exception:

        db.session.rollback()

        flash(
            "Loan approval and disbursement failed. "
            "No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.admin_loans"))


# =====================================================
# ADMIN: REJECT LOAN
# =====================================================

@main.route(
    "/admin/loans/<int:loan_id>/reject",
    methods=["POST"]
)
@admin_required
def reject_loan(loan_id):

    loan = db.session.get(Loan, loan_id)

    if loan is None:
        abort(404)

    if loan.status != "PENDING":

        flash(
            "This loan application has already been processed.",
            "warning"
        )

        return redirect(url_for("main.admin_loans"))

    try:

        loan.status = "REJECTED"

        notification = Notification(
            user_id=loan.user_id,
            message=(
                f"Your simulated loan application #{loan.id} "
                f"has been rejected by the bank administrator."
            )
        )

        db.session.add(notification)
        db.session.commit()

        flash(
            f"Loan #{loan.id} rejected successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        flash(
            "Unable to reject this loan application.",
            "danger"
        )

    return redirect(url_for("main.admin_loans"))

# =========================================================
# CUSTOMER: PROFILE DEACTIVATION REQUEST
# =========================================================

def get_profile_deactivation_blockers(user):

    blockers = []

    # -----------------------------------------------------
    # BANK ACCOUNTS
    # -----------------------------------------------------

    accounts = db.session.scalars(
        select(BankAccount).where(
            BankAccount.user_id == user.id
        )
    ).all()

    for account in accounts:

        status = (account.status or "").upper()
        balance = account.balance or Decimal("0.00")

        if status not in ["CLOSED", "REJECTED"]:
            blockers.append(
                f"Bank account {account.account_number} "
                f"is still {status or 'UNSPECIFIED'}."
            )

        if balance != Decimal("0.00"):
            blockers.append(
                f"Bank account {account.account_number} "
                "still has a balance."
            )

    # -----------------------------------------------------
    # JOINT ACCOUNT MEMBERSHIPS
    # -----------------------------------------------------

    joint_memberships = db.session.scalars(
        select(JointAccountMember).where(
            JointAccountMember.user_id == user.id,
            JointAccountMember.status == "ACCEPTED"
        )
    ).all()

    checked_joint_accounts = set()

    for member in joint_memberships:

        joint_account = member.joint_account

        if joint_account is None:
            continue

        if joint_account.id in checked_joint_accounts:
            continue

        checked_joint_accounts.add(joint_account.id)

        linked_account = joint_account.account

        if linked_account is None:
            blockers.append(
                "An accepted joint-account membership "
                "requires administrator review."
            )
            continue

        joint_status = (
            linked_account.status or ""
        ).upper()

        joint_balance = (
            linked_account.balance or Decimal("0.00")
        )

        if joint_status not in ["CLOSED", "REJECTED"]:
            blockers.append(
                f"Joint account {linked_account.account_number} "
                "must be closed before profile deactivation."
            )

        if joint_balance != Decimal("0.00"):
            blockers.append(
                f"Joint account {linked_account.account_number} "
                "still has a balance."
            )

    # -----------------------------------------------------
    # OUTSTANDING LOANS
    # -----------------------------------------------------

    outstanding_loan = db.session.scalar(
        select(Loan.id).where(
            Loan.user_id == user.id,
            Loan.outstanding_balance > Decimal("0.00")
        ).limit(1)
    )

    if outstanding_loan:
        blockers.append(
            "You have an outstanding loan balance."
        )

    # -----------------------------------------------------
    # BANK CARDS
    # -----------------------------------------------------

    cards = db.session.scalars(
        select(BankCard).where(
            BankCard.user_id == user.id
        )
    ).all()

    for card in cards:

        card_status = (card.status or "").upper()

        card_balance = (
            card.outstanding_balance or Decimal("0.00")
        )

        if card_balance > Decimal("0.00"):
            blockers.append(
                f"Bank card #{card.id} has an outstanding balance."
            )

        if card_status == "PENDING":
            blockers.append(
                f"Bank card #{card.id} has a pending application."
            )

        elif card_status not in [
            "ACTIVE",
            "SUSPENDED",
            "CLOSED",
            "REJECTED"
        ]:
            blockers.append(
                f"Bank card #{card.id} has an unsupported status."
            )

    # -----------------------------------------------------
    # MOBILE WALLET
    # -----------------------------------------------------

    mobile_wallet = db.session.scalar(
        select(MobileWallet).where(
            MobileWallet.user_id == user.id
        )
    )

    if mobile_wallet:

        wallet_status = (
            mobile_wallet.status or ""
        ).upper()

        wallet_balance = (
            mobile_wallet.balance or Decimal("0.00")
        )

        if wallet_status != "CLOSED":
            blockers.append(
                "Your mobile wallet must be closed."
            )

        if wallet_balance != Decimal("0.00"):
            blockers.append(
                "Your mobile wallet still has a balance."
            )

    # -----------------------------------------------------
    # FOREX WALLETS
    # -----------------------------------------------------

    forex_wallets = db.session.scalars(
        select(ForexWallet).where(
            ForexWallet.user_id == user.id
        )
    ).all()

    for wallet in forex_wallets:

        wallet_status = (
            wallet.status or ""
        ).upper()

        wallet_balance = (
            wallet.balance or Decimal("0.000000")
        )

        if wallet_status != "CLOSED":
            blockers.append(
                f"Forex wallet #{wallet.id} must be closed."
            )

        if wallet_balance != Decimal("0.000000"):
            blockers.append(
                f"Forex wallet #{wallet.id} still has a balance."
            )

    return blockers, cards


@main.route(
    "/profile-deactivation",
    methods=["GET", "POST"]
)
@customer_required
def request_profile_deactivation():

    user = db.session.get(User, current_user.id)

    if user is None or user.role != "customer":
        abort(403)

    latest_request = db.session.scalar(
        select(CustomerDeactivationRequest)
        .where(
            CustomerDeactivationRequest.user_id == user.id
        )
        .order_by(
            CustomerDeactivationRequest.requested_at.desc()
        )
        .limit(1)
    )

    if (
        latest_request
        and latest_request.status == "PENDING"
    ):
        return render_template(
            "customer/profile_deactivation.html",
            latest_request=latest_request,
            blockers=[]
        )

    blockers, cards = get_profile_deactivation_blockers(user)

    if request.method == "POST":

        reason = (
            request.form.get("reason") or ""
        ).strip()

        if len(reason) < 10:

            flash(
                "Please provide a reason of at least 10 characters.",
                "danger"
            )

        elif len(reason) > 1000:

            flash(
                "Your reason cannot exceed 1,000 characters.",
                "danger"
            )

        elif blockers:

            flash(
                "Your profile does not yet meet the deactivation requirements.",
                "danger"
            )

        else:

            try:

                deactivation_request = CustomerDeactivationRequest(
                    user_id=user.id,
                    reason=reason,
                    status="PENDING"
                )

                db.session.add(deactivation_request)
                db.session.commit()

                flash(
                    "Your profile deactivation request has been submitted "
                    "for administrator review.",
                    "success"
                )

                return redirect(
                    url_for("main.request_profile_deactivation")
                )

            except Exception:

                db.session.rollback()

                current_app.logger.exception(
                    "Profile deactivation request submission failed."
                )

                flash(
                    "Unable to submit your request. Please try again.",
                    "danger"
                )

    return render_template(
        "customer/profile_deactivation.html",
        latest_request=latest_request,
        blockers=blockers
    )


# =========================================================
# ADMIN: CUSTOMER PROFILE DEACTIVATION MANAGEMENT
# =========================================================

@main.route("/admin/customer-deactivations")
@admin_required
def admin_customer_deactivations():

    deactivation_requests = db.session.scalars(
        select(CustomerDeactivationRequest)
        .order_by(
            CustomerDeactivationRequest.requested_at.desc()
        )
    ).all()

    pending_count = sum(
        1 for item in deactivation_requests
        if item.status == "PENDING"
    )

    return render_template(
        "admin/customer_deactivations.html",
        deactivation_requests=deactivation_requests,
        pending_count=pending_count
    )


@main.route(
    "/admin/customer-deactivations/<int:request_id>",
    methods=["GET", "POST"]
)
@admin_required
def admin_customer_deactivation_detail(request_id):

    deactivation_request = db.session.get(
        CustomerDeactivationRequest,
        request_id
    )

    if deactivation_request is None:
        abort(404)

    customer = db.session.get(
        User,
        deactivation_request.user_id
    )

    if customer is None:
        abort(404)

    profile = customer.profile

    blockers, cards = get_profile_deactivation_blockers(
        customer
    )

    if request.method == "POST":

        decision = (
            request.form.get("decision") or ""
        ).strip().upper()

        admin_comment = (
            request.form.get("admin_comment") or ""
        ).strip()

        if deactivation_request.status != "PENDING":

            flash(
                "This request has already been reviewed.",
                "warning"
            )

            return redirect(
                url_for(
                    "main.admin_customer_deactivation_detail",
                    request_id=request_id
                )
            )

        elif decision not in ["APPROVE", "REJECT"]:

            flash(
                "Invalid administrator decision.",
                "danger"
            )

        elif len(admin_comment) < 5:

            flash(
                "Please provide an administrator comment "
                "of at least 5 characters.",
                "danger"
            )

        elif len(admin_comment) > 1000:

            flash(
                "Administrator comments cannot exceed 1,000 characters.",
                "danger"
            )

        elif decision == "APPROVE" and not customer.is_active:

            flash(
                "This customer profile is already inactive.",
                "warning"
            )

        elif decision == "APPROVE" and blockers:

            flash(
                "Approval blocked. Outstanding requirements "
                "must be resolved first.",
                "danger"
            )

        else:

            try:

                if decision == "APPROVE":

                    # Close eligible cards with zero outstanding balances.
                    for card in cards:

                        if (card.status or "").upper() in [
                            "ACTIVE",
                            "SUSPENDED"
                        ]:
                            card.status = "CLOSED"

                    # Preserve the customer and all historical records.
                    customer.is_active = False

                    deactivation_request.status = "APPROVED"

                else:

                    deactivation_request.status = "REJECTED"

                deactivation_request.reviewed_by = current_user.id
                deactivation_request.reviewed_at = datetime.utcnow()
                deactivation_request.admin_comment = admin_comment

                db.session.commit()

                flash(
                    (
                        "Customer profile deactivation approved. "
                        "Customer login access has been disabled."
                        if decision == "APPROVE"
                        else "Customer profile deactivation request rejected."
                    ),
                    "success"
                )

                return redirect(
                    url_for("main.admin_customer_deactivations")
                )

            except Exception:

                db.session.rollback()

                current_app.logger.exception(
                    "Customer profile deactivation review failed."
                )

                flash(
                    "Unable to save the administrator decision.",
                    "danger"
                )

    return render_template(
        "admin/customer_deactivation_detail.html",
        deactivation_request=deactivation_request,
        customer=customer,
        profile=profile,
        blockers=blockers
    )

# ADMIN: CUSTOMER MANAGEMENT
# =====================================================

@main.route("/admin/customers")
@admin_required
def customer_management():

    search = request.args.get("search", "").strip()

    query = (
        select(User)
        .outerjoin(CustomerProfile)
        .where(User.role == "customer")
    )

    if search:

        pattern = f"%{search}%"

        query = query.where(
            or_(
                User.username.ilike(pattern),
                User.email.ilike(pattern),
                CustomerProfile.full_name.ilike(pattern),
                CustomerProfile.phone.ilike(pattern),
                User.accounts.any(
                    BankAccount.account_number.ilike(pattern)
                )
            )
        )

    customers = db.session.scalars(
        query.distinct().order_by(User.created_at.desc())
    ).all()

    return render_template(
        "admin/customer.html",
        customers=customers,
        search=search
    )
# =====================================================
# ADMIN: INDIVIDUAL CUSTOMER PROFILE
# =====================================================

@main.route("/admin/customers/<int:customer_id>")
@admin_required
def customer_profile(customer_id):

    # 1. FIND THE CUSTOMER
    customer = db.session.get(User, customer_id)

    if customer is None or customer.role != "customer":
        abort(404)

    # 2. CUSTOMER PERSONAL INFORMATION
    profile = customer.profile

    # 3. CUSTOMER BANK ACCOUNTS
    accounts = db.session.scalars(
        select(BankAccount)
        .where(BankAccount.user_id == customer.id)
        .order_by(BankAccount.created_at.desc())
    ).all()

    # 4. ACCOUNT MANAGEMENT HISTORY
    account_ids = [
        account.id for account in accounts
    ]

    audit_logs = []

    if account_ids:

        audit_logs = db.session.scalars(
            select(AccountAuditLog)
            .where(
                AccountAuditLog.account_id.in_(account_ids)
            )
            .order_by(AccountAuditLog.created_at.desc())
        ).all()

    # 5. CUSTOMER SUPPORT CONVERSATIONS
    support_tickets = db.session.scalars(
        select(SupportTicket)
        .where(SupportTicket.user_id == customer.id)
        .order_by(SupportTicket.created_at.desc())
    ).all()

    # 6. DISPLAY CUSTOMER PROFILE
    return render_template(
        "admin/customer_profile.html",
        customer=customer,
        profile=profile,
        accounts=accounts,
        audit_logs=audit_logs,
        support_tickets=support_tickets
    )

# =====================================================
# ADMIN: SUSPEND CUSTOMER ACCOUNT
# =====================================================

@main.route(
    "/admin/accounts/<int:account_id>/suspend",
    methods=["POST"]
)
@admin_required
def suspend_customer_account(account_id):

    account = db.session.get(BankAccount, account_id)

    if account is None:
        abort(404)

    reason = request.form.get("reason", "").strip()

    if not reason or len(reason) > 500:

        flash(
            "Please provide a valid reason (maximum 500 characters).",
            "danger"
        )

        return redirect(
            url_for(
                "main.customer_profile",
                customer_id=account.user_id
            )
        )

    if account.status != "ACTIVE":

        flash(
            "Only active accounts can be suspended.",
            "warning"
        )

        return redirect(
            url_for(
                "main.customer_profile",
                customer_id=account.user_id
            )
        )

    try:

        account.status = "SUSPENDED"

        audit = AccountAuditLog(
            account_id=account.id,
            admin_user_id=current_user.id,
            action="SUSPENDED",
            reason=reason
        )

        notification = Notification(
            user_id=account.user_id,
            message=(
                f"Your {account.account_type} account "
                f"ending in {account.account_number[-4:]} "
                "has been suspended. Please contact customer "
                "support for further assistance."
            )
        )

        db.session.add(audit)
        db.session.add(notification)

        db.session.commit()

        flash(
            "Customer account suspended successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        flash(
            "An error occurred while suspending the account.",
            "danger"
        )

    return redirect(
        url_for(
            "main.customer_profile",
            customer_id=account.user_id
        )
    )


# =====================================================
# ADMIN: REACTIVATE CUSTOMER ACCOUNT
# =====================================================

@main.route(
    "/admin/accounts/<int:account_id>/reactivate",
    methods=["POST"]
)
@admin_required
def reactivate_customer_account(account_id):

    account = db.session.get(BankAccount, account_id)

    if account is None:
        abort(404)

    reason = request.form.get("reason", "").strip()

    if not reason or len(reason) > 500:

        flash(
            "Please provide a valid reason (maximum 500 characters).",
            "danger"
        )

        return redirect(
            url_for(
                "main.customer_profile",
                customer_id=account.user_id
            )
        )

    if account.status != "SUSPENDED":

        flash(
            "Only suspended accounts can be reactivated.",
            "warning"
        )

        return redirect(
            url_for(
                "main.customer_profile",
                customer_id=account.user_id
            )
        )

    try:

        account.status = "ACTIVE"

        audit = AccountAuditLog(
            account_id=account.id,
            admin_user_id=current_user.id,
            action="REACTIVATED",
            reason=reason
        )

        notification = Notification(
            user_id=account.user_id,
            message=(
                f"Your {account.account_type} account "
                f"ending in {account.account_number[-4:]} "
                "has been reactivated."
            )
        )

        db.session.add(audit)
        db.session.add(notification)

        db.session.commit()

        flash(
            "Customer account reactivated successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        flash(
            "An error occurred while reactivating the account.",
            "danger"
        )

    return redirect(
        url_for(
            "main.customer_profile",
            customer_id=account.user_id
        )
    )
    # =====================================================
# ADMIN: PENDING ACCOUNT APPLICATIONS
# =====================================================

@main.route("/admin/pending-accounts")
@admin_required
def pending_account_applications():

    pending_accounts = db.session.scalars(
        select(BankAccount)
        .where(
            BankAccount.status.in_([
                "PENDING",
                "AWAITING_APPROVAL"
            ])
        )
        .order_by(
            BankAccount.created_at.asc()
        )
    ).all()

    return render_template(
        "admin/pending_accounts.html",
        accounts=pending_accounts
    )
# =====================================================
# ADMIN: APPROVE ACCOUNT APPLICATION
# =====================================================

@main.route(
    "/admin/accounts/<int:account_id>/approve",
    methods=["POST"]
)
@admin_required
def approve_account(account_id):

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id
        )
    )

    if account is None:
        abort(404)

    if account.status != "AWAITING_APPROVAL":

        flash(
            "This account is not ready for approval. "
            "The opening deposit requirement must first be completed.",
            "warning"
        )

        return redirect(
            url_for("main.pending_account_applications")
        )

    total_opening_deposits = db.session.scalar(
        select(
            func.coalesce(func.sum(Transaction.amount), 0)
        ).where(
            Transaction.recipient_account_id == account.id,
            Transaction.transaction_type == "DEPOSIT",
            Transaction.status == "COMPLETED"
        )
    ) or Decimal("0.00")

    minimum_deposit = (
        account.minimum_opening_deposit or Decimal("0.00")
    )

    if not account.opening_deposit_received:

        flash(
            "Approval denied. The opening deposit has not been confirmed.",
            "danger"
        )

        return redirect(
            url_for("main.pending_account_applications")
        )

    if total_opening_deposits < minimum_deposit:

        flash(
            "Approval denied. The recorded deposits do not meet "
            "the minimum opening deposit requirement.",
            "danger"
        )

        return redirect(
            url_for("main.pending_account_applications")
        )

    if account.balance < minimum_deposit:

        flash(
            "Approval denied. The account balance is below "
            "the minimum opening deposit.",
            "danger"
        )

        return redirect(
            url_for("main.pending_account_applications")
        )

    try:

        account.status = "ACTIVE"

        notification = Notification(
            user_id=account.user_id,
            message=(
                f"Congratulations! Your {account.account_type.title()} "
                f"account has been approved and activated. "
                f"Your account number is {account.account_number}."
            )
        )

        audit = AccountAuditLog(
            account_id=account.id,
            admin_user_id=current_user.id,
            action="APPROVED",
            reason=(
                "Minimum opening deposit verified. "
                "Account application approved."
            )
        )

        db.session.add(notification)
        db.session.add(audit)

        db.session.commit()

        flash(
            "Account approved and activated successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        flash(
            "Unable to approve this application. Please try again.",
            "danger"
        )

    return redirect(
        url_for("main.pending_account_applications")
    )


# =====================================================
# ADMIN: REJECT ACCOUNT APPLICATION
# =====================================================

@main.route(
    "/admin/accounts/<int:account_id>/reject",
    methods=["POST"]
)
@admin_required
def reject_account(account_id):

    account = db.session.get(BankAccount, account_id)

    if account is None:
        abort(404)

    if (account.status or "").upper() not in [
        "PENDING",
        "AWAITING_APPROVAL"
    ]:

        flash(
            "This account application has already been processed.",
            "warning"
        )

        return redirect(
            url_for("main.pending_account_applications")
        )

    rejection_reason = request.form.get(
        "rejection_reason",
        ""
    ).strip()

    if not rejection_reason:

        flash(
            "Please provide a reason for rejecting the application.",
            "danger"
        )

        return redirect(
            url_for("main.pending_account_applications")
        )

    if len(rejection_reason) > 500:

        flash(
            "The rejection reason must not exceed 500 characters.",
            "danger"
        )

        return redirect(
            url_for("main.pending_account_applications")
        )

    try:

        account.status = "REJECTED"

        notification = Notification(
            user_id=account.user_id,
            message=(
                f"Your {account.account_type.title()} account "
                f"application was not approved. "
                f"Reason: {rejection_reason}"
            )
        )

        audit = AccountAuditLog(
            account_id=account.id,
            admin_user_id=current_user.id,
            action="REJECTED",
            reason=rejection_reason
        )

        db.session.add(notification)
        db.session.add(audit)

        db.session.commit()

        flash(
            "Account application rejected successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        flash(
            "Unable to reject this application. Please try again.",
            "danger"
        )

    return redirect(
        url_for("main.pending_account_applications")
    )


# =====================================================
# ADMIN: TRANSACTION MONITORING
# =====================================================

@main.route("/admin/transactions")
@admin_required
def admin_transactions():

    search = request.args.get("search", "").strip()
    transaction_type = request.args.get("type", "").strip()
    status = request.args.get("status", "").strip()

    query = select(Transaction)

    if search:

        query = query.where(
            Transaction.reference.ilike(f"%{search}%")
        )

    if transaction_type:

        query = query.where(
            Transaction.transaction_type == transaction_type
        )

    if status:

        query = query.where(
            Transaction.status == status
        )

    transactions = db.session.scalars(
        query.order_by(Transaction.created_at.desc())
    ).all()

    return render_template(
        "admin/transactions.html",
        transactions=transactions,
        search=search,
        selected_type=transaction_type,
        selected_status=status
    )


# =====================================================
# CUSTOMER: TRANSACTION HISTORY
# =====================================================

@main.route("/transactions")
@customer_required
def customer_transactions():

    customer_accounts = db.session.scalars(
        select(BankAccount).where(
            BankAccount.user_id == current_user.id
        )
    ).all()

    account_ids = [
        account.id for account in customer_accounts
    ]

    transactions = []

    if account_ids:

        query = select(Transaction).where(
            or_(
                Transaction.sender_account_id.in_(account_ids),
                Transaction.recipient_account_id.in_(account_ids)
            )
        )

        transaction_type = request.args.get(
            "type", ""
        ).strip().upper()

        if transaction_type:

            query = query.where(
                Transaction.transaction_type == transaction_type
            )

        status = request.args.get(
            "status", ""
        ).strip().upper()

        if status:

            query = query.where(
                Transaction.status == status
            )

        transactions = db.session.scalars(
            query.order_by(Transaction.created_at.desc())
        ).all()

    return render_template(
        "customer/transactions.html",
        transactions=transactions,
        accounts=customer_accounts,
        selected_type=request.args.get("type", ""),
        selected_status=request.args.get("status", "")
    )
    # =====================================================
# MARTOQUINZ BANK — DEMO WATERMARK GENERATOR
# =====================================================

def create_demo_watermark():

    logo_path = os.path.join(
        current_app.root_path,
        "static",
        "images",
        "BANK_LOGO.jpg"
    )

    size = 600

    stamp = Image.new("RGBA", (size, size), (255, 255, 255, 0))

    draw = ImageDraw.Draw(stamp)

    navy = (20, 33, 61, 65)
    gold = (184, 134, 11, 85)

    # OUTER CIRCULAR STAMP
    draw.ellipse(
        (35, 35, 565, 565),
        outline=gold,
        width=12
    )

    draw.ellipse(
        (55, 55, 545, 545),
        outline=navy,
        width=5
    )

    # LOAD COMPANY LOGO
    logo = Image.open(logo_path).convert("RGBA")
    logo.thumbnail((230, 230))

    logo_layer = Image.new(
        "RGBA",
        (250, 250),
        (255, 255, 255, 0)
    )

    logo_layer.alpha_composite(
        logo,
        (
            (250 - logo.width) // 2,
            (250 - logo.height) // 2
        )
    )

    stamp.alpha_composite(logo_layer, (175, 115))

    # FONT
    try:
        font_demo = ImageFont.truetype("arialbd.ttf", 85)
        font_small = ImageFont.truetype("arialbd.ttf", 25)
    except OSError:
        font_demo = ImageFont.load_default()
        font_small = ImageFont.load_default()

    # DEMO TEXT
    draw.text(
        (300, 305),
        "DEMO",
        fill=navy,
        font=font_demo,
        anchor="mm",
        stroke_width=2,
        stroke_fill=gold
    )

    draw.text(
        (300, 415),
        "AUTHENTICATED",
        fill=gold,
        font=font_small,
        anchor="mm"
    )

    draw.text(
        (300, 455),
        "SIMULATION ONLY",
        fill=navy,
        font=font_small,
        anchor="mm"
    )

    # RETURN TRANSPARENT PNG IN MEMORY
    output = io.BytesIO()
    stamp.save(output, format="PNG")
    output.seek(0)

    return output
    # =====================================================
# CUSTOMER: BANK STATEMENTS
# =====================================================

@main.route("/bank-statements")
@customer_required
def bank_statements():

    accounts = db.session.scalars(
        select(BankAccount).where(
            BankAccount.user_id == current_user.id,
            BankAccount.status == "ACTIVE"
        ).order_by(BankAccount.created_at.desc())
    ).all()

    return render_template(
        "customer/bank_statements.html",
        accounts=accounts
    )


# =====================================================
# CUSTOMER: DOWNLOAD EXCEL BANK STATEMENT
# =====================================================

@main.route(
    "/bank-statements/download",
    methods=["POST"]
)
@customer_required
def download_bank_statement():

    account_id = request.form.get("account_id", type=int)
    start_date_text = request.form.get("start_date", "").strip()
    end_date_text = request.form.get("end_date", "").strip()
    password = request.form.get("password", "")

    # ---------------------------------------------
    # VALIDATE ACCOUNT OWNERSHIP
    # ---------------------------------------------

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id,
            BankAccount.status == "ACTIVE"
        )
    ) if account_id else None

    if account is None:
        flash(
            "Please select a valid active account.",
            "danger"
        )
        return redirect(url_for("main.bank_statements"))

    # ---------------------------------------------
    # SIMULATED AUTHENTICATION
    # ---------------------------------------------

    if not password or not current_user.check_password(password):

        flash(
            "Statement verification failed. Check your password.",
            "danger"
        )

        return redirect(url_for("main.bank_statements"))

    # ---------------------------------------------
    # VALIDATE DATE RANGE
    # ---------------------------------------------

    try:

        start_date = datetime.strptime(
            start_date_text,
            "%Y-%m-%d"
        ).date()

        end_date = datetime.strptime(
            end_date_text,
            "%Y-%m-%d"
        ).date()

    except ValueError:

        flash(
            "Please provide valid statement dates.",
            "danger"
        )

        return redirect(url_for("main.bank_statements"))

    if start_date > end_date:

        flash(
            "The start date cannot be after the end date.",
            "danger"
        )

        return redirect(url_for("main.bank_statements"))

    if end_date > datetime.utcnow().date():

        flash(
            "The end date cannot be in the future.",
            "danger"
        )

        return redirect(url_for("main.bank_statements"))

    if (end_date - start_date).days > 366:

        flash(
            "Please select a statement period of 366 days or less.",
            "danger"
        )

        return redirect(url_for("main.bank_statements"))

    # ---------------------------------------------
    # FETCH ACCOUNT TRANSACTIONS
    # ---------------------------------------------

    start_datetime = datetime.combine(
        start_date,
        datetime.min.time()
    )

    end_datetime = datetime.combine(
        end_date + timedelta(days=1),
        datetime.min.time()
    )

    transactions = db.session.scalars(
        select(Transaction).where(
            or_(
                Transaction.sender_account_id == account.id,
                Transaction.recipient_account_id == account.id
            ),
            Transaction.created_at >= start_datetime,
            Transaction.created_at < end_datetime
        ).order_by(Transaction.created_at.asc())
    ).all()

    # ---------------------------------------------
    # GENERATE EXCEL WORKBOOK
    # ---------------------------------------------

    workbook = Workbook()

    worksheet = workbook.active
    worksheet.title = "Bank Statement"

    worksheet.merge_cells("A1:H1")
    worksheet["A1"] = "MARTOQUINZ BANK"
    worksheet["A1"].font = Font(
        bold=True,
        size=18,
        color="FFFFFF"
    )
    worksheet["A1"].fill = PatternFill(
        "solid",
        fgColor="14213D"
    )
    worksheet["A1"].alignment = Alignment(
        horizontal="center"
    )

    worksheet.merge_cells("A2:H2")
    worksheet["A2"] = "ACCOUNT STATEMENT — EDUCATIONAL SIMULATION"
    worksheet["A2"].font = Font(
        bold=True,
        color="B8860B"
    )
    worksheet["A2"].alignment = Alignment(
        horizontal="center"
    )

    worksheet.append([])
    worksheet.append(["Account Number", account.account_number])
    worksheet.append(["Account Type", account.account_type.title()])
    worksheet.append(["Statement Period", f"{start_date} to {end_date}"])
    worksheet.append([
        "Current Account Balance",
        float(account.balance or Decimal("0.00"))
    ])


    worksheet.append([])
    worksheet.append([
        "Date",
        "Reference",
        "Description",
        "Transaction Type",
        "Debit (KES)",
        "Credit (KES)",
        "Status",
        "Direction"
    ])

    # CREATE SPACE FOR THE DEMO AUTHENTICATION STAMP
    worksheet.insert_rows(9, 5)

        # ---------------------------------------------
    # PROFESSIONAL DEMO AUTHENTICATION PANEL
    # ---------------------------------------------

    # SECTION HEADING
    worksheet.merge_cells("A9:D9")

    worksheet["A9"] = "DOCUMENT AUTHENTICATION"

    worksheet["A9"].font = Font(
        bold=True,
        size=11,
        color="FFFFFF"
    )

    worksheet["A9"].fill = PatternFill(
        "solid",
        fgColor="14213D"
    )

    worksheet["A9"].alignment = Alignment(
        horizontal="center",
        vertical="center"
    )

    worksheet.row_dimensions[9].height = 25

    # AUTHENTICATION DETAILS
    authentication_details = [
        ("Authentication Status", "VERIFIED (SIMULATION)"),
        ("Authentication Method", "Customer Password Verification"),
        ("Generated On", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Document Classification", "DEMO - NOT AN OFFICIAL BANK STATEMENT")
    ]

    for row_number, (label, value) in enumerate(
        authentication_details,
        start=10
    ):

        worksheet.cell(row=row_number, column=1, value=label)
        worksheet.cell(row=row_number, column=2, value=value)

        worksheet.cell(row=row_number, column=1).font = Font(
            bold=True,
            color="14213D"
        )

        worksheet.cell(row=row_number, column=2).font = Font(
            color="14213D"
        )

        worksheet.cell(row=row_number, column=1).alignment = Alignment(
            vertical="center"
        )

        worksheet.cell(row=row_number, column=2).alignment = Alignment(
            vertical="center",
            wrap_text=True
        )

        for column in range(1, 5):

            worksheet.cell(
                row=row_number,
                column=column
            ).border = Border(
                bottom=Side(
                    style="thin",
                    color="D9DEE8"
                )
            )

    # HIGHLIGHT SIMULATED VERIFICATION
    worksheet["B10"].font = Font(
        bold=True,
        color="008000"
    )

    # HIGHLIGHT DEMO CLASSIFICATION
    worksheet["B13"].font = Font(
        bold=True,
        color="C00000"
    )

    worksheet["B13"].fill = PatternFill(
        "solid",
        fgColor="FFF2CC"
    )

    # ROW HEIGHTS
    for row_number in range(10, 14):
        worksheet.row_dimensions[row_number].height = 23

    # ---------------------------------------------
    # EMBED COMPANY-BASED DEMO WATERMARK
    # ---------------------------------------------

    watermark = create_demo_watermark()

    demo_image = ExcelImage(watermark)

    demo_image.width = 120
    demo_image.height = 120

    worksheet.add_image(demo_image, "F3")
    # TRANSACTION TABLE HEADER
    header_row = 14

    for cell in worksheet[header_row]:

        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )

        cell.fill = PatternFill(
            "solid",
            fgColor="14213D"
        )

        cell.alignment = Alignment(
            horizontal="center"
        )

    total_debits = Decimal("0.00")
    total_credits = Decimal("0.00")

    for transaction in transactions:

        is_debit = (
            transaction.sender_account_id == account.id
        )

        debit = (
            transaction.amount
            if is_debit
            else Decimal("0.00")
        )

        credit = (
            transaction.amount
            if not is_debit
            else Decimal("0.00")
        )

        if transaction.status == "COMPLETED":

            if is_debit:
                total_debits += transaction.amount
            else:
                total_credits += transaction.amount

        worksheet.append([
            transaction.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            transaction.reference,
            transaction.description or "",
            transaction.transaction_type,
            float(debit),
            float(credit),
            transaction.status,
            "Debit" if is_debit else "Credit"
        ])

    # ---------------------------------------------
    # STATEMENT TOTALS
    # ---------------------------------------------

    worksheet.append([])

    worksheet.append([
        "TOTAL DEBITS",
        float(total_debits)
    ])

    worksheet.append([
        "TOTAL CREDITS",
        float(total_credits)
    ])

    worksheet.append([
    "CURRENT BALANCE (AT GENERATION)",
    float(account.balance or Decimal("0.00"))
])
        # ---------------------------------------------
    # PROFESSIONAL TRANSACTION TABLE FORMATTING
    # ---------------------------------------------

    first_transaction_row = 15
    last_transaction_row = 14 + len(transactions)

    # ALTERNATING TRANSACTION ROW COLOURS
    for row_number in range(
        first_transaction_row,
        last_transaction_row + 1
    ):

        row_fill = (
            "FFFFFF"
            if row_number % 2 == 1
            else "F2F5FA"
        )

        for cell in worksheet[row_number]:

            cell.fill = PatternFill(
                "solid",
                fgColor=row_fill
            )

            cell.alignment = Alignment(
                vertical="center"
            )

            cell.border = Border(
                bottom=Side(
                    style="thin",
                    color="D9DEE8"
                )
            )

        worksheet.row_dimensions[row_number].height = 23

        # DATE ALIGNMENT
        worksheet.cell(
            row=row_number,
            column=1
        ).alignment = Alignment(
            horizontal="center",
            vertical="center"
        )

        # REFERENCE ALIGNMENT
        worksheet.cell(
            row=row_number,
            column=2
        ).alignment = Alignment(
            horizontal="left",
            vertical="center"
        )

        # DESCRIPTION WRAPPING
        worksheet.cell(
            row=row_number,
            column=3
        ).alignment = Alignment(
            vertical="center",
            wrap_text=True
        )

        # DEBIT AMOUNTS
        worksheet.cell(
            row=row_number,
            column=5
        ).font = Font(
            color="C00000"
        )

        # CREDIT AMOUNTS
        worksheet.cell(
            row=row_number,
            column=6
        ).font = Font(
            color="008000"
        )

        # STATUS FORMATTING
        status_cell = worksheet.cell(
            row=row_number,
            column=7
        )

        status = str(status_cell.value or "").upper()

        if status == "COMPLETED":

            status_cell.font = Font(
                bold=True,
                color="008000"
            )

        elif status in ["PENDING", "PROCESSING"]:

            status_cell.font = Font(
                bold=True,
                color="BF9000"
            )

        elif status in ["FAILED", "REJECTED", "CANCELLED"]:

            status_cell.font = Font(
                bold=True,
                color="C00000"
            )

    # ---------------------------------------------
    # HIGHLIGHT STATEMENT TOTALS
    # ---------------------------------------------

    totals_start_row = 16 + len(transactions)

    for row_number in range(
        totals_start_row,
        totals_start_row + 3
    ):

        for cell in worksheet[row_number][:2]:

            cell.font = Font(
                bold=True,
                color="14213D"
            )

            cell.fill = PatternFill(
                "solid",
                fgColor="E8EDF5"
            )

            cell.border = Border(
                top=Side(
                    style="thin",
                    color="B8860B"
                ),
                bottom=Side(
                    style="thin",
                    color="B8860B"
                )
            )

    # TOTAL DEBITS
    worksheet.cell(
        row=totals_start_row,
        column=2
    ).font = Font(
        bold=True,
        color="C00000"
    )

    # TOTAL CREDITS
    worksheet.cell(
        row=totals_start_row + 1,
        column=2
    ).font = Font(
        bold=True,
        color="008000"
    )

    # CURRENT BALANCE
    for cell in worksheet[totals_start_row + 2][:2]:

        cell.fill = PatternFill(
            "solid",
            fgColor="14213D"
        )

        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )

    worksheet.row_dimensions[totals_start_row + 2].height = 28

    # ---------------------------------------------
    # ---------------------------------------------
    # FINANCIAL NUMBER FORMATTING
    # ---------------------------------------------

    kes_format = '"KES" #,##0.00'

    # TRANSACTION DEBIT AND CREDIT COLUMNS
    for row_number in range(
        first_transaction_row,
        last_transaction_row + 1
    ):

        for column_number in [5, 6]:

            worksheet.cell(
                row=row_number,
                column=column_number
            ).number_format = kes_format

    # ACCOUNT BALANCE IN ACCOUNT INFORMATION
    worksheet["B8"].number_format = kes_format

    # STATEMENT TOTALS
    for row_number in range(
        totals_start_row,
        totals_start_row + 3
    ):

        worksheet.cell(
            row=row_number,
            column=2
        ).number_format = kes_format

    # FREEZE TRANSACTION TABLE HEADER
    worksheet.freeze_panes = "A15"

    # ---------------------------------------------
    # FORMAT EXCEL COLUMNS
    # ---------------------------------------------

    column_widths = {
        "A": 32,
        "B": 25,
        "C": 40,
        "D": 20,
        "E": 18,
        "F": 18,
        "G": 18,
        "H": 15
    }

    for column, width in column_widths.items():

        worksheet.column_dimensions[column].width = width

    # ---------------------------------------------
    # CREATE DOWNLOAD FILE
    # ---------------------------------------------

    output = io.BytesIO()

    workbook.save(output)
    output.seek(0)

    filename = (
        f"Martoquinz_Statement_"
        f"{account.account_number}_"
        f"{start_date}_{end_date}.xlsx"
    )

    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )
    # =====================================================
# ADMIN: LARGE TRANSACTION DOCUMENT REVIEWS
# =====================================================

@main.route("/admin/transaction-reviews")
@admin_required
def admin_transaction_reviews():

    pending_reviews = db.session.scalars(
        select(TransactionReview)
        .join(
            Transaction,
            TransactionReview.transaction_id == Transaction.id
        )
        .where(
            TransactionReview.status == "PENDING",
            Transaction.status == "UNDER_REVIEW",
            Transaction.transaction_type == "DEPOSIT",
            Transaction.amount > Decimal("1000000.00")
        )
        .order_by(TransactionReview.submitted_at.desc())
    ).all()

    return render_template(
        "admin/transaction_reviews.html",
        reviews=pending_reviews
    )
    # =====================================================
# ADMIN: LARGE TRANSACTION REVIEW DETAILS
# =====================================================

@main.route("/admin/transaction-reviews/<int:review_id>")
@admin_required
def admin_transaction_review_detail(review_id):

    review = db.session.get(
        TransactionReview,
        review_id
    )

    if review is None:
        abort(404)

    transaction = review.transaction

    if (
        transaction is None
        or transaction.transaction_type != "DEPOSIT"
        or transaction.amount <= Decimal("1000000.00")
        or transaction.status != "UNDER_REVIEW"
        or review.status != "PENDING"
    ):
        abort(404)

    return render_template(
        "admin/transaction_review_detail.html",
        review=review,
        transaction=transaction,
        account=transaction.recipient
    )
    # =====================================================
# ADMIN: VIEW LARGE TRANSACTION EVIDENCE
# =====================================================

@main.route(
    "/admin/transaction-reviews/<int:review_id>/document"
)
@admin_required
def admin_transaction_review_document(review_id):

    review = db.session.get(
        TransactionReview,
        review_id
    )

    if review is None:
        abort(404)

    transaction = review.transaction

    if (
        transaction is None
        or transaction.transaction_type != "DEPOSIT"
        or transaction.amount <= Decimal("1000000.00")
        or transaction.status != "UNDER_REVIEW"
        or review.status != "PENDING"
        or not review.evidence_path
    ):
        abort(404)

    storage_directory = Path(
        current_app.config["TRANSACTION_DOCUMENT_DIR"]
    ).resolve()

    document_path = (
        storage_directory / review.evidence_path
    ).resolve()

    # Prevent access to files outside the document directory.
    if document_path.parent != storage_directory:
        abort(404)

    if not document_path.is_file():
        abort(404)

    return send_file(
        document_path,
        as_attachment=True,
        download_name=(
            review.evidence_filename
            or document_path.name
        )
    )
    # =====================================================
# ADMIN: APPROVE OR REJECT LARGE DEPOSIT
# =====================================================

@main.route(
    "/admin/transaction-reviews/<int:review_id>/decision",
    methods=["POST"]
)
@admin_required
def admin_transaction_review_decision(review_id):

    decision = request.form.get(
        "decision", ""
    ).strip().upper()

    admin_comment = request.form.get(
        "admin_comment", ""
    ).strip()

    if decision not in ("APPROVE", "REJECT"):

        flash("Invalid transaction review decision.", "danger")

        return redirect(
            url_for("main.admin_transaction_reviews")
        )

    if len(admin_comment) > 2000:

        flash("Administrator comment is too long.", "danger")

        return redirect(
            url_for("main.admin_transaction_reviews")
        )

    if decision == "REJECT" and not admin_comment:

        flash(
            "Provide a reason before rejecting this deposit.",
            "warning"
        )

        return redirect(
            url_for(
                "main.admin_transaction_review_detail",
                review_id=review_id
            )
        )

    review = db.session.get(
        TransactionReview,
        review_id
    )

    if review is None:
        abort(404)

    transaction = review.transaction

    if (
        transaction is None
        or transaction.transaction_type != "DEPOSIT"
        or transaction.amount <= Decimal("1000000.00")
        or transaction.status != "UNDER_REVIEW"
        or review.status != "PENDING"
    ):

        flash(
            "This transaction has already been processed "
            "or is not eligible for review.",
            "warning"
        )

        return redirect(
            url_for("main.admin_transaction_reviews")
        )

    account = transaction.recipient

    if (
        account is None
        or account.user_id != review.user_id
    ):

        current_app.logger.error(
            "Transaction review integrity failure: review %s",
            review_id
        )

        flash(
            "The linked customer account could not be verified.",
            "danger"
        )

        return redirect(
            url_for("main.admin_transaction_reviews")
        )

    # APPROVAL REQUIRES AN EXISTING SUPPORTING DOCUMENT.
    if decision == "APPROVE":

        if not review.evidence_path or not review.evidence_filename:

            flash(
                "Approval requires supporting documentation.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.admin_transaction_review_detail",
                    review_id=review_id
                )
            )

        storage_directory = Path(
            current_app.config["TRANSACTION_DOCUMENT_DIR"]
        ).resolve()

        document_path = (
            storage_directory / review.evidence_path
        ).resolve()

        if (
            document_path.parent != storage_directory
            or not document_path.is_file()
        ):

            flash(
                "The supporting document is missing or invalid. "
                "The deposit cannot be approved.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.admin_transaction_review_detail",
                    review_id=review_id
                )
            )

    try:

        reviewed_at = datetime.utcnow()

        # ATOMICALLY CLAIM THE PENDING REVIEW.
        # Only one administrator can successfully process it.

        review_update = db.session.execute(
            update(TransactionReview)
            .where(
                TransactionReview.id == review_id,
                TransactionReview.status == "PENDING"
            )
            .values(
                status=(
                    "APPROVED"
                    if decision == "APPROVE"
                    else "REJECTED"
                ),
                reviewed_by=current_user.id,
                reviewed_at=reviewed_at,
                admin_comment=admin_comment or None
            )
        )

        if review_update.rowcount != 1:

            db.session.rollback()

            flash(
                "This review has already been processed.",
                "warning"
            )

            return redirect(
                url_for("main.admin_transaction_reviews")
            )

        # UPDATE THE TRANSACTION STATUS.
        transaction_update = db.session.execute(
            update(Transaction)
            .where(
                Transaction.id == transaction.id,
                Transaction.status == "UNDER_REVIEW",
                Transaction.transaction_type == "DEPOSIT"
            )
            .values(
                status=(
                    "COMPLETED"
                    if decision == "APPROVE"
                    else "REJECTED"
                )
            )
        )

        if transaction_update.rowcount != 1:

            raise RuntimeError(
                "Transaction status could not be updated."
            )

        if decision == "APPROVE":

            # CREDIT THE CUSTOMER ACCOUNT EXACTLY ONCE.
            account_update = db.session.execute(
                update(BankAccount)
                .where(
                    BankAccount.id == account.id,
                    BankAccount.user_id == review.user_id,
                    BankAccount.status == "ACTIVE"
                )
                .values(
                    balance=(
                        BankAccount.balance
                        + transaction.amount
                    )
                )
            )

            if account_update.rowcount != 1:

                raise RuntimeError(
                    "Customer account could not be credited."
                )

            notification_message = (
                f"Your large simulated deposit of "
                f"KES {transaction.amount:,.2f} "
                f"(Reference: {transaction.reference}) "
                f"has been approved and credited to your account."
            )

            success_message = (
                f"Deposit {transaction.reference} approved. "
                f"KES {transaction.amount:,.2f} credited."
            )

        else:

            notification_message = (
                f"Your large simulated deposit of "
                f"KES {transaction.amount:,.2f} "
                f"(Reference: {transaction.reference}) "
                f"has been rejected. "
                f"Administrator reason: {admin_comment}"
            )

            success_message = (
                f"Deposit {transaction.reference} rejected. "
                "No funds were credited."
            )

        # NOTIFY THE CUSTOMER.
        notification = Notification(
            user_id=review.user_id,
            message=notification_message
        )

        db.session.add(notification)

        # SAVE THE DECISION, TRANSACTION AND BALANCE TOGETHER.
        db.session.commit()

        flash(success_message, "success")

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Failed to process transaction review %s",
            review_id
        )

        flash(
            "The transaction review could not be completed. "
            "No changes were saved.",
            "danger"
        )

    return redirect(
        url_for("main.admin_transaction_reviews")
    )
# =====================================================
# CUSTOMER: LARGE DEPOSIT DOCUMENT SUBMISSION
# =====================================================

@main.route(
    "/transactions/<int:transaction_id>/evidence",
    methods=["GET", "POST"]
)
@customer_required
def upload_transaction_evidence(transaction_id):

    # 1. FIND A TRANSACTION BELONGING TO THIS CUSTOMER.
    transaction = db.session.scalar(
        select(Transaction)
        .join(
            BankAccount,
            Transaction.recipient_account_id == BankAccount.id
        )
        .where(
            Transaction.id == transaction_id,
            BankAccount.user_id == current_user.id
        )
    )

    if transaction is None:
        abort(404)

    # 2. VERIFY THAT THIS IS A LARGE DEPOSIT UNDER REVIEW.
    if (
        transaction.transaction_type != "DEPOSIT"
        or transaction.amount <= Decimal("1000000.00")
        or transaction.status != "UNDER_REVIEW"
    ):
        flash(
            "This transaction is not eligible for document submission.",
            "danger"
        )
        return redirect(url_for("main.customer_transactions"))

    # 3. FIND THE ASSOCIATED REVIEW RECORD.
    review = db.session.scalar(
        select(TransactionReview).where(
            TransactionReview.transaction_id == transaction.id
        )
    )

    if review is None or review.status != "PENDING":
        flash(
            "This transaction is no longer awaiting documentation review.",
            "warning"
        )
        return redirect(url_for("main.customer_transactions"))

    # 4. PROCESS DOCUMENT SUBMISSION.
    if request.method == "POST":

        uploaded_file = request.files.get("evidence")

        customer_note = request.form.get(
            "customer_note", ""
        ).strip()

        if uploaded_file is None or not uploaded_file.filename:
            flash(
                "Please select a document to upload.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.upload_transaction_evidence",
                    transaction_id=transaction.id
                )
            )

        # Validate the filename and extension.
        original_filename = secure_filename(
            uploaded_file.filename
        )

        if not original_filename:
            flash(
                "The selected filename is invalid.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.upload_transaction_evidence",
                    transaction_id=transaction.id
                )
            )

        extension = Path(original_filename).suffix.lower().lstrip(".")

        allowed_extensions = current_app.config[
            "TRANSACTION_DOCUMENT_ALLOWED_EXTENSIONS"
        ]

        if extension not in allowed_extensions:
            flash(
                "Only PDF, JPG, JPEG and PNG documents are accepted.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.upload_transaction_evidence",
                    transaction_id=transaction.id
                )
            )

        # Check the actual uploaded file size.
        maximum_size = current_app.config["MAX_CONTENT_LENGTH"]

        file_content = uploaded_file.read(maximum_size + 1)

        uploaded_file.seek(0)

        if len(file_content) == 0:
            flash(
                "The selected document is empty.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.upload_transaction_evidence",
                    transaction_id=transaction.id
                )
            )

        if len(file_content) > maximum_size:
            flash(
                "The document exceeds the maximum size of 5 MB.",
                "danger"
            )

            return redirect(
                url_for(
                    "main.upload_transaction_evidence",
                    transaction_id=transaction.id
                )
            )

        # 5. PREPARE PRIVATE DOCUMENT STORAGE.
        storage_directory = Path(
            current_app.config["TRANSACTION_DOCUMENT_DIR"]
        )

        storage_directory.mkdir(
            parents=True,
            exist_ok=True
        )

        # Generate a unique storage filename.
        stored_filename = (
            secrets.token_hex(24) + "." + extension
        )

        destination = storage_directory / stored_filename

        old_filename = review.evidence_path

        try:

            # Save the new document.
            uploaded_file.save(str(destination))

            # Update the existing review record.
            review.evidence_path = stored_filename
            review.evidence_filename = original_filename
            review.customer_note = customer_note
            review.submitted_at = datetime.utcnow()

            db.session.commit()

            # Remove the previous document after successful commit.
            if old_filename and old_filename != stored_filename:

                old_file = storage_directory / old_filename

                if old_file.exists():
                    old_file.unlink()

            flash(
                "Your supporting document has been submitted successfully.",
                "success"
            )

        except Exception:

            db.session.rollback()

            if destination.exists():
                destination.unlink()

            current_app.logger.exception(
                "Large transaction document upload failed."
            )

            flash(
                "Document submission failed. Please try again.",
                "danger"
            )

        return redirect(
            url_for("main.customer_transactions")
        )

    # 6. DISPLAY THE DOCUMENT SUBMISSION PAGE.
    return render_template(
        "customer/upload_transaction_evidence.html",
        transaction=transaction,
        review=review
    )

# =====================================================
# LOGOUT
# =====================================================

@main.route("/logout")
@login_required
def logout():

    logout_user()

    flash(
        "You have successfully logged out.",
        "success"
    )

    return redirect(url_for("main.index"))


# =====================================================
# CUSTOMER: LOAN MANAGEMENT
# =====================================================

@main.route("/loans", methods=["GET", "POST"])
@customer_required
def customer_loans():

    form = LoanApplicationForm()

    active_accounts = db.session.scalars(
        select(BankAccount)
        .where(
            BankAccount.user_id == current_user.id,
            BankAccount.status == "ACTIVE"
        )
        .order_by(BankAccount.created_at.desc())
    ).all()

    form.account_id.choices = [
        (
            account.id,
            f"{account.account_number} - "
            f"{account.account_type.title()}"
        )
        for account in active_accounts
    ]

    if form.validate_on_submit():

        account = db.session.scalar(
            select(BankAccount).where(
                BankAccount.id == form.account_id.data,
                BankAccount.user_id == current_user.id,
                BankAccount.status == "ACTIVE"
            )
        )

        if account is None:

            flash(
                "Please select a valid active bank account.",
                "danger"
            )

            return redirect(url_for("main.customer_loans"))

        principal = form.principal.data

        if principal is None or principal <= Decimal("0.00"):

            flash(
                "Enter a valid loan amount.",
                "danger"
            )

            return redirect(url_for("main.customer_loans"))

        principal = principal.quantize(Decimal("0.01"))

        try:

            loan = Loan(
                user_id=current_user.id,
                account_id=account.id,
                principal=principal,
                interest_rate=Decimal("10.00"),
                outstanding_balance=Decimal("0.00"),
                status="PENDING"
            )

            notification = Notification(
                user_id=current_user.id,
                message=(
                    f"Your simulated loan application for "
                    f"KES {principal:,.2f} has been submitted "
                    f"and is awaiting administrator review."
                )
            )

            db.session.add(loan)
            db.session.add(notification)
            db.session.commit()

            flash(
                "Your loan application has been submitted successfully.",
                "success"
            )

            return redirect(url_for("main.customer_loans"))

        except Exception:

            db.session.rollback()

            flash(
                "Unable to submit your loan application. Please try again.",
                "danger"
            )

    loans = db.session.scalars(
        select(Loan)
        .where(Loan.user_id == current_user.id)
        .order_by(Loan.application_date.desc())
    ).all()

    return render_template(
        "customer/loans.html",
        form=form,
        loans=loans,
        accounts=active_accounts
    )
# =====================================================
# ADMIN: BANK CARD MANAGEMENT
# =====================================================

@main.route("/admin/cards", methods=["GET"])
@admin_required
def admin_cards():

    search = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "").upper()
    card_type_filter = request.args.get("card_type", "").upper()

    # -------------------------------------------------
    # BASE QUERY
    # -------------------------------------------------

    query = (
        select(BankCard, User, BankAccount)
        .join(User, BankCard.user_id == User.id)
        .join(BankAccount, BankCard.account_id == BankAccount.id)
    )

    # -------------------------------------------------
    # SEARCH
    # -------------------------------------------------

    if search:

        search_pattern = f"%{search}%"

        search_conditions = [
            User.username.ilike(search_pattern),
            User.email.ilike(search_pattern),
            BankAccount.account_number.ilike(search_pattern)
        ]

        if search.isdigit():
            search_conditions.append(
                BankCard.id == int(search)
            )

        query = query.where(or_(*search_conditions))

    # -------------------------------------------------
    # STATUS FILTER
    # -------------------------------------------------

    allowed_statuses = [
        "PENDING",
        "ACTIVE",
        "SUSPENDED",
        "REJECTED"
    ]

    if status_filter in allowed_statuses:
        query = query.where(
            BankCard.status == status_filter
        )
    else:
        status_filter = ""

    # -------------------------------------------------
    # CARD TYPE FILTER
    # -------------------------------------------------

    allowed_card_types = ["DEBIT", "CREDIT"]

    if card_type_filter in allowed_card_types:
        query = query.where(
            BankCard.card_type == card_type_filter
        )
    else:
        card_type_filter = ""

    # -------------------------------------------------
    # FETCH CARD RECORDS
    # -------------------------------------------------

    card_records = db.session.execute(
        query.order_by(BankCard.created_at.desc())
    ).all()

    # -------------------------------------------------
    # DASHBOARD STATISTICS
    # -------------------------------------------------

    total_cards = db.session.scalar(
        select(func.count(BankCard.id))
    ) or 0

    pending_cards = db.session.scalar(
        select(func.count(BankCard.id))
        .where(BankCard.status == "PENDING")
    ) or 0

    active_cards = db.session.scalar(
        select(func.count(BankCard.id))
        .where(BankCard.status == "ACTIVE")
    ) or 0

    suspended_cards = db.session.scalar(
        select(func.count(BankCard.id))
        .where(BankCard.status == "SUSPENDED")
    ) or 0

    rejected_cards = db.session.scalar(
        select(func.count(BankCard.id))
        .where(BankCard.status == "REJECTED")
    ) or 0

    # -------------------------------------------------
    # RENDER ADMIN CARD MANAGEMENT PAGE
    # -------------------------------------------------

    return render_template(
        "admin/cards.html",
        card_records=card_records,
        total_cards=total_cards,
        pending_cards=pending_cards,
        active_cards=active_cards,
        suspended_cards=suspended_cards,
        rejected_cards=rejected_cards,
        search=search,
        status_filter=status_filter,
        card_type_filter=card_type_filter
    )
    # =========================================================
# MARTOQUINZ PRECIOUS METALS ADMINISTRATION
# SIMULATION ONLY
# =========================================================


# ---------------------------------------------------------
# ADMIN: PRECIOUS METALS MANAGEMENT PAGE
# ---------------------------------------------------------

@main.route("/admin/precious-metals", methods=["GET"])
@admin_required
def admin_precious_metals():

    metals = db.session.scalars(
        select(PreciousMetal)
        .order_by(PreciousMetal.name.asc())
    ).all()

    price_history = db.session.scalars(
        select(MetalPrice)
        .order_by(MetalPrice.effective_at.desc())
        .limit(100)
    ).all()

    metal_transactions = db.session.scalars(
        select(MetalTransaction)
        .order_by(MetalTransaction.created_at.desc())
        .limit(100)
    ).all()

    total_metals = db.session.scalar(
        select(func.count(PreciousMetal.id))
    ) or 0

    active_metals = db.session.scalar(
        select(func.count(PreciousMetal.id))
        .where(PreciousMetal.is_active.is_(True))
    ) or 0

    total_metal_transactions = db.session.scalar(
        select(func.count(MetalTransaction.id))
    ) or 0

    return render_template(
        "admin/precious_metals.html",
        metals=metals,
        price_history=price_history,
        metal_transactions=metal_transactions,
        total_metals=total_metals,
        active_metals=active_metals,
        total_metal_transactions=total_metal_transactions
    )


# ---------------------------------------------------------
# ADMIN: REGISTER A PRECIOUS METAL
# ---------------------------------------------------------

@main.route(
    "/admin/precious-metals/add",
    methods=["POST"]
)
@admin_required
def admin_add_precious_metal():

    name = request.form.get("name", "").strip()
    symbol = request.form.get("symbol", "").strip().upper()
    unit = request.form.get("unit", "GRAM").strip().upper()

    if (
        not name
        or not symbol
        or len(name) > 50
        or len(symbol) > 10
        or len(unit) > 20
    ):

        flash(
            "Enter valid metal details. Check the field lengths.",
            "danger"
        )

        return redirect(url_for("main.admin_precious_metals"))

    if not re.fullmatch(r"[A-Z0-9]+", symbol):

        flash(
            "Metal symbol must contain only letters and numbers.",
            "danger"
        )

        return redirect(url_for("main.admin_precious_metals"))

    if not re.fullmatch(r"[A-Z]+", unit):

        flash(
            "Unit must contain letters only.",
            "danger"
        )

        return redirect(url_for("main.admin_precious_metals"))

    try:

        existing_metal = db.session.scalar(
            select(PreciousMetal).where(
                or_(
                    PreciousMetal.name.ilike(name),
                    PreciousMetal.symbol == symbol
                )
            )
        )

        if existing_metal:

            flash(
                "A metal with this name or symbol already exists.",
                "warning"
            )

            return redirect(url_for("main.admin_precious_metals"))

        metal = PreciousMetal(
            name=name,
            symbol=symbol,
            unit=unit,
            is_active=True
        )

        db.session.add(metal)
        db.session.commit()

        flash(
            f"{name} registered successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Precious metal registration failed."
        )

        flash(
            "Metal registration failed. No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.admin_precious_metals"))


# ---------------------------------------------------------
# ADMIN: ACTIVATE / DEACTIVATE A METAL
# ---------------------------------------------------------

@main.route(
    "/admin/precious-metals/<int:metal_id>/toggle",
    methods=["POST"]
)
@admin_required
def admin_toggle_precious_metal(metal_id):

    metal = db.session.get(PreciousMetal, metal_id)

    if metal is None:
        abort(404)

    try:

        metal.is_active = not metal.is_active

        db.session.commit()

        status = (
            "activated"
            if metal.is_active
            else "deactivated"
        )

        flash(
            f"{metal.name} has been {status}.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Precious metal status update failed. "
            "Metal ID: %s",
            metal_id
        )

        flash(
            "The metal status could not be updated.",
            "danger"
        )

    return redirect(url_for("main.admin_precious_metals"))


# ---------------------------------------------------------
# ADMIN: UPDATE METAL PRICES
# ---------------------------------------------------------

@main.route(
    "/admin/precious-metals/<int:metal_id>/price",
    methods=["POST"]
)
@admin_required
def admin_update_metal_price(metal_id):

    metal = db.session.get(PreciousMetal, metal_id)

    if metal is None:
        abort(404)

    try:

        customer_buy_price = Decimal(
            request.form.get(
                "customer_buy_price", ""
            ).strip()
        )

        bank_buyback_price = Decimal(
            request.form.get(
                "bank_buyback_price", ""
            ).strip()
        )

        if (
            not customer_buy_price.is_finite()
            or not bank_buyback_price.is_finite()
        ):
            raise ValueError("Invalid price.")

        if (
            customer_buy_price <= 0
            or bank_buyback_price <= 0
        ):
            raise ValueError("Prices must be positive.")

        customer_buy_price = customer_buy_price.quantize(
            Decimal("0.0001"),
            rounding=ROUND_HALF_UP
        )

        bank_buyback_price = bank_buyback_price.quantize(
            Decimal("0.0001"),
            rounding=ROUND_HALF_UP
        )

        if (
            customer_buy_price > Decimal("99999999999.9999")
            or bank_buyback_price > Decimal("99999999999.9999")
        ):
            raise ValueError("Price exceeds permitted limit.")

        if bank_buyback_price > customer_buy_price:

            flash(
                "The bank buyback price cannot exceed "
                "the customer purchase price.",
                "danger"
            )

            return redirect(url_for("main.admin_precious_metals"))

    except (ValueError, InvalidOperation, TypeError):

        flash(
            "Enter valid positive prices with no more than "
            "four decimal places.",
            "danger"
        )

        return redirect(url_for("main.admin_precious_metals"))

    try:

        # Deactivate the previous active price.
        previous_prices = db.session.scalars(
            select(MetalPrice)
            .where(
                MetalPrice.metal_id == metal.id,
                MetalPrice.is_active.is_(True)
            )
            .with_for_update()
        ).all()

        for previous_price in previous_prices:
            previous_price.is_active = False

        # Create a new price record.
        new_price = MetalPrice(
            metal_id=metal.id,
            customer_buy_price=customer_buy_price,
            bank_buyback_price=bank_buyback_price,
            is_active=True
        )

        db.session.add(new_price)

        db.session.commit()

        flash(
            f"Demonstration prices updated for {metal.name}.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Precious metal price update failed. "
            "Metal ID: %s",
            metal_id
        )

        flash(
            "Price update failed. No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.admin_precious_metals"))

# =========================================================
# ADMIN: FOREX MANAGEMENT
# =========================================================

@main.route("/admin/forex", methods=["GET"])
@admin_required
def admin_forex():

    currencies = db.session.scalars(
        select(ForexCurrency)
        .order_by(ForexCurrency.currency_code.asc())
    ).all()

    rate_history = db.session.scalars(
        select(ForexRate)
        .order_by(ForexRate.effective_at.desc())
        .limit(100)
    ).all()

    forex_wallets = db.session.scalars(
        select(ForexWallet)
        .order_by(ForexWallet.updated_at.desc())
        .limit(100)
    ).all()

    forex_transactions = db.session.scalars(
        select(ForexTransaction)
        .order_by(ForexTransaction.created_at.desc())
        .limit(100)
    ).all()

    total_currencies = db.session.scalar(
        select(func.count(ForexCurrency.id))
    ) or 0

    active_currencies = db.session.scalar(
        select(func.count(ForexCurrency.id))
        .where(ForexCurrency.is_active.is_(True))
    ) or 0

    total_forex_wallets = db.session.scalar(
        select(func.count(ForexWallet.id))
    ) or 0

    total_forex_transactions = db.session.scalar(
        select(func.count(ForexTransaction.id))
    ) or 0

    return render_template(
        "admin/forex.html",
        currencies=currencies,
        rate_history=rate_history,
        forex_wallets=forex_wallets,
        forex_transactions=forex_transactions,
        total_currencies=total_currencies,
        active_currencies=active_currencies,
        total_forex_wallets=total_forex_wallets,
        total_forex_transactions=total_forex_transactions
    )
# =========================================================
# ADMIN: CLOSE A FOREX WALLET
# =========================================================

@main.route(
    "/admin/forex/wallets/<int:wallet_id>/close",
    methods=["POST"]
)
@admin_required
def admin_close_forex_wallet(wallet_id):

    wallet = db.session.get(
        ForexWallet,
        wallet_id
    )

    if wallet is None:
        abort(404)

    if wallet.status not in ("ACTIVE", "SUSPENDED"):

        flash(
            "This Forex wallet cannot be closed in its current status.",
            "warning"
        )

        return redirect(url_for("main.admin_forex"))

    if Decimal(str(wallet.balance)) != Decimal("0"):

        flash(
            "The Forex wallet must have a zero balance before closure.",
            "danger"
        )

        return redirect(url_for("main.admin_forex"))

    try:

        wallet.status = "CLOSED"
        wallet.updated_at = datetime.utcnow()

        db.session.commit()

        flash(
            "Forex wallet closed successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Forex wallet closure failed."
        )

        flash(
            "Unable to close the Forex wallet. Please try again.",
            "danger"
        )

    return redirect(url_for("main.admin_forex"))

# =========================================================
# ADMIN: REGISTER A FOREX CURRENCY
# =========================================================

@main.route(
    "/admin/forex/currencies/add",
    methods=["POST"]
)
@admin_required
def admin_add_forex_currency():

    currency_code = request.form.get(
        "currency_code", ""
    ).strip().upper()

    currency_name = request.form.get(
        "currency_name", ""
    ).strip()

    symbol = request.form.get(
        "symbol", ""
    ).strip()

    if (
        not re.fullmatch(r"[A-Z]{3}", currency_code)
        or not currency_name
        or len(currency_name) > 100
        or len(symbol) > 10
    ):

        flash(
            "Enter a valid three-letter currency code, "
            "currency name and symbol.",
            "danger"
        )

    try:

        existing_currency = db.session.scalar(
            select(ForexCurrency).where(
                ForexCurrency.currency_code == currency_code
            )
        )

        if existing_currency:

            flash(
                "This currency code is already registered.",
                "warning"
            )

            return redirect(url_for("main.admin_forex"))

        currency = ForexCurrency(
            currency_code=currency_code,
            currency_name=currency_name,
            symbol=symbol or None,
            is_active=True
        )

        db.session.add(currency)
        db.session.commit()

        flash(
            f"{currency_code} registered successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Forex currency registration failed."
        )

        flash(
            "Currency registration failed. No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.admin_forex"))


# =========================================================
# ADMIN: ACTIVATE / DEACTIVATE FOREX CURRENCY
# =========================================================

@main.route(
    "/admin/forex/currencies/<int:currency_id>/toggle",
    methods=["POST"]
)
@admin_required
def admin_toggle_forex_currency(currency_id):

    currency = db.session.get(
        ForexCurrency,
        currency_id
    )

    if currency is None:
        abort(404)

    try:

        currency.is_active = not currency.is_active

        db.session.commit()

        status = (
            "activated"
            if currency.is_active
            else "deactivated"
        )

        flash(
            f"{currency.currency_code} has been {status}.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Forex currency status update failed. "
            "Currency ID: %s",
            currency_id
        )

        flash(
            "Currency status could not be updated.",
            "danger"
        )

    return redirect(url_for("main.admin_forex"))


# =========================================================
# ADMIN: UPDATE FOREX EXCHANGE RATES
# =========================================================

@main.route(
    "/admin/forex/currencies/<int:currency_id>/rate",
    methods=["POST"]
)
@admin_required
def admin_update_forex_rate(currency_id):

    currency = db.session.get(
        ForexCurrency,
        currency_id
    )

    if currency is None:
        abort(404)

    if not currency.is_active:

        flash(
            "Activate this currency before setting its rates.",
            "warning"
        )

        return redirect(url_for("main.admin_forex"))

    try:

        customer_buy_rate = Decimal(
            request.form.get(
                "customer_buy_rate", ""
            ).strip()
        )

        bank_buyback_rate = Decimal(
            request.form.get(
                "bank_buyback_rate", ""
            ).strip()
        )

        if (
            not customer_buy_rate.is_finite()
            or not bank_buyback_rate.is_finite()
        ):
            raise ValueError("Invalid exchange rate.")

        if (
            customer_buy_rate <= 0
            or bank_buyback_rate <= 0
        ):
            raise ValueError("Rates must be positive.")

        customer_buy_rate = customer_buy_rate.quantize(
            Decimal("0.0001"),
            rounding=ROUND_HALF_UP
        )

        bank_buyback_rate = bank_buyback_rate.quantize(
            Decimal("0.0001"),
            rounding=ROUND_HALF_UP
        )

        maximum_rate = Decimal("99999999999.9999")

        if (
            customer_buy_rate > maximum_rate
            or bank_buyback_rate > maximum_rate
        ):
            raise ValueError("Rate exceeds permitted limit.")

        if bank_buyback_rate > customer_buy_rate:

            flash(
                "The bank buyback rate cannot exceed "
                "the customer purchase rate.",
                "danger"
            )

            return redirect(url_for("main.admin_forex"))

    except (ValueError, InvalidOperation, TypeError):

        flash(
            "Enter valid positive exchange rates "
            "with no more than four decimal places.",
            "danger"
        )

        return redirect(url_for("main.admin_forex"))

    try:

        previous_rates = db.session.scalars(
            select(ForexRate)
            .where(
                ForexRate.currency_id == currency.id,
                ForexRate.is_active.is_(True)
            )
            .with_for_update()
        ).all()

        for previous_rate in previous_rates:
            previous_rate.is_active = False

        new_rate = ForexRate(
            currency_id=currency.id,
            customer_buy_rate=customer_buy_rate,
            bank_buyback_rate=bank_buyback_rate,
            is_active=True
        )

        db.session.add(new_rate)
        db.session.commit()

        flash(
            f"Demonstration exchange rates updated for "
            f"{currency.currency_code}.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Forex rate update failed. Currency ID: %s",
            currency_id
        )

        flash(
            "Exchange rate update failed. No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.admin_forex"))
# =====================================================
# CUSTOMER FOREX: ACCOUNT SELECTION
# =====================================================

def get_customer_forex_accounts(lock=False):
    """
    Return all active, individually owned customer accounts.

    Joint accounts are excluded until their transaction
    approval workflow is implemented.
    """

    account_query = (
    select(BankAccount)
    .where(
        BankAccount.user_id == current_user.id,
        BankAccount.status == "ACTIVE",
        BankAccount.account_type == "normal",
        ~BankAccount.id.in_(
            select(JointAccount.account_id)
        )
    )
    .order_by(BankAccount.id.desc())
)

    if lock:
        account_query = account_query.with_for_update()

    return db.session.scalars(account_query).all()


# =====================================================
# CUSTOMER FOREX: DASHBOARD
# =====================================================

@main.route("/forex", methods=["GET"])
@customer_required
def forex_dashboard():

    currencies = db.session.scalars(
        select(ForexCurrency)
        .where(ForexCurrency.is_active.is_(True))
        .order_by(ForexCurrency.currency_code)
    ).all()

    wallets = db.session.scalars(
        select(ForexWallet)
        .where(
            ForexWallet.user_id == current_user.id
        )
        .order_by(ForexWallet.id.desc())
    ).all()

    rates = {}

    for currency in currencies:

        latest_rate = db.session.scalars(
            select(ForexRate)
            .where(
                ForexRate.currency_id == currency.id,
                ForexRate.is_active.is_(True)
            )
            .order_by(
                ForexRate.effective_at.desc(),
                ForexRate.id.desc()
            )
            .limit(1)
        ).first()

        rates[currency.id] = latest_rate

    return render_template(
        "customer/forex_dashboard.html",
        currencies=currencies,
        wallets=wallets,
        rates=rates
    )


# =====================================================
# CUSTOMER FOREX: BUY FOREIGN CURRENCY
# =====================================================

@main.route("/forex/buy", methods=["GET", "POST"])
@customer_required
def forex_buy():

    currencies = db.session.scalars(
        select(ForexCurrency)
        .where(ForexCurrency.is_active.is_(True))
        .order_by(ForexCurrency.currency_code)
    ).all()

    accounts = get_customer_forex_accounts()

    if request.method == "GET":

        return render_template(
            "customer/forex_buy.html",
            currencies=currencies,
            accounts=accounts
        )

    try:

        currency_id = int(
            request.form.get("currency_id", "")
        )

        account_id = int(
            request.form.get("account_id", "")
        )

        foreign_amount = Decimal(
            request.form.get("foreign_amount", "").strip()
        )

        if not foreign_amount.is_finite():
            raise ValueError("Invalid amount.")

        if foreign_amount <= 0:
            raise ValueError("Amount must be positive.")

        if foreign_amount.as_tuple().exponent < -6:
            raise ValueError(
                "Foreign amount cannot exceed six decimal places."
            )

        foreign_amount = foreign_amount.quantize(
            Decimal("0.000001"),
            rounding=ROUND_HALF_UP
        )

    except (ValueError, InvalidOperation, TypeError):

        flash(
            "Enter a valid currency, account and positive amount. "
            "Foreign amounts support up to six decimal places.",
            "danger"
        )

        return redirect(url_for("main.forex_buy"))

    try:

        currency = db.session.scalar(
            select(ForexCurrency)
            .where(
                ForexCurrency.id == currency_id,
                ForexCurrency.is_active.is_(True)
            )
        )

        if currency is None:
            raise ValueError("Selected currency is unavailable.")

        account = db.session.scalar(
            select(BankAccount)
            .where(
                BankAccount.id == account_id,
                BankAccount.user_id == current_user.id,
                BankAccount.status == "ACTIVE",
                BankAccount.account_type == "normal",
                ~BankAccount.id.in_(
                    select(JointAccount.account_id)
                )
            )
            .with_for_update()
        )

        if account is None:
            raise ValueError(
                "Select one of your active individual bank accounts."
            )

        rate = db.session.scalar(
            select(ForexRate)
            .where(
                ForexRate.currency_id == currency.id,
                ForexRate.is_active.is_(True)
            )
            .order_by(
                ForexRate.effective_at.desc(),
                ForexRate.id.desc()
            )
            .limit(1)
            .with_for_update()
        )

        if rate is None:
            raise ValueError(
                "No active exchange rate is available for this currency."
            )

        exchange_rate = Decimal(str(rate.customer_buy_rate))

        kes_amount = (
            foreign_amount * exchange_rate
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        account_balance = Decimal(str(account.balance or 0))

        if account_balance < kes_amount:
            raise ValueError(
                "Insufficient KES balance in the selected account."
            )

        wallet = db.session.scalar(
            select(ForexWallet)
            .where(
                ForexWallet.user_id == current_user.id,
                ForexWallet.currency_id == currency.id
            )
            .with_for_update()
        )

        if wallet is None:

            wallet = ForexWallet(
                user_id=current_user.id,
                currency_id=currency.id,
                balance=Decimal("0.000000"),
                status="ACTIVE"
            )

            db.session.add(wallet)
            db.session.flush()

        if wallet.status != "ACTIVE":
            raise ValueError(
                "Your Forex wallet for this currency is not active."
            )

        account.balance = account_balance - kes_amount

        wallet.balance = (
            Decimal(str(wallet.balance or 0))
            + foreign_amount
        ).quantize(
            Decimal("0.000001"),
            rounding=ROUND_HALF_UP
        )

        reference = (
            "MQFX" + secrets.token_hex(8).upper()
        )

        forex_transaction = ForexTransaction(
            reference=reference,
            user_id=current_user.id,
            account_id=account.id,
            currency_id=currency.id,
            transaction_type="BUY",
            foreign_amount=foreign_amount,
            exchange_rate=exchange_rate,
            kes_amount=kes_amount,
            status="COMPLETED",
            description=(
                f"Demonstration purchase of "
                f"{currency.currency_code}"
            )
        )

        db.session.add(forex_transaction)
        db.session.commit()

        flash(
            "Demonstration Forex purchase completed successfully.",
            "success"
        )

        return redirect(
            url_for(
                "main.forex_receipt",
                transaction_id=forex_transaction.id
            )
        )

    except ValueError as error:

        db.session.rollback()

        flash(str(error), "danger")

        return redirect(url_for("main.forex_buy"))

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Customer Forex purchase failed. User ID: %s",
            current_user.id
        )

        flash(
            "The Forex purchase could not be completed. "
            "No changes were saved.",
            "danger"
        )

        return redirect(url_for("main.forex_buy"))


# =====================================================
# CUSTOMER FOREX: SELL FOREIGN CURRENCY
# =====================================================

@main.route("/forex/sell", methods=["GET", "POST"])
@customer_required
def forex_sell():

    wallets = db.session.scalars(
        select(ForexWallet)
        .where(
            ForexWallet.user_id == current_user.id,
            ForexWallet.status == "ACTIVE"
        )
        .order_by(ForexWallet.id.desc())
    ).all()

    accounts = get_customer_forex_accounts()

    if request.method == "GET":

        return render_template(
            "customer/forex_sell.html",
            wallets=wallets,
            accounts=accounts
        )

    try:

        currency_id = int(
            request.form.get("currency_id", "")
        )

        account_id = int(
            request.form.get("account_id", "")
        )

        foreign_amount = Decimal(
            request.form.get("foreign_amount", "").strip()
        )

        if not foreign_amount.is_finite():
            raise ValueError("Invalid amount.")

        if foreign_amount <= 0:
            raise ValueError("Amount must be positive.")

        if foreign_amount.as_tuple().exponent < -6:
            raise ValueError(
                "Foreign amount cannot exceed six decimal places."
            )

        foreign_amount = foreign_amount.quantize(
            Decimal("0.000001"),
            rounding=ROUND_HALF_UP
        )

    except (ValueError, InvalidOperation, TypeError):

        flash(
            "Enter a valid currency, account and positive amount.",
            "danger"
        )

        return redirect(url_for("main.forex_sell"))

    try:

        currency = db.session.scalar(
            select(ForexCurrency)
            .where(
                ForexCurrency.id == currency_id,
                ForexCurrency.is_active.is_(True)
            )
        )

        if currency is None:
            raise ValueError("Selected currency is unavailable.")

        account = db.session.scalar(
            select(BankAccount)
            .where(
                BankAccount.id == account_id,
                BankAccount.user_id == current_user.id,
                BankAccount.account_type == "normal",
                ~BankAccount.id.in_(
                    select(JointAccount.account_id)
                )
            )
            .with_for_update()
        )

        if account is None:
            raise ValueError(
                "Select one of your active individual bank accounts."
            )

        wallet = db.session.scalar(
            select(ForexWallet)
            .where(
                ForexWallet.user_id == current_user.id,
                ForexWallet.currency_id == currency.id
            )
            .with_for_update()
        )

        if wallet is None or wallet.status != "ACTIVE":
            raise ValueError(
                "You do not have an active wallet for this currency."
            )

        wallet_balance = Decimal(
            str(wallet.balance or 0)
        )

        if wallet_balance < foreign_amount:
            raise ValueError(
                "Insufficient foreign currency wallet balance."
            )

        rate = db.session.scalar(
            select(ForexRate)
            .where(
                ForexRate.currency_id == currency.id,
                ForexRate.is_active.is_(True)
            )
            .order_by(
                ForexRate.effective_at.desc(),
                ForexRate.id.desc()
            )
            .limit(1)
            .with_for_update()
        )

        if rate is None:
            raise ValueError(
                "No active exchange rate is available for this currency."
            )

        exchange_rate = Decimal(str(rate.bank_buyback_rate))

        kes_amount = (
            foreign_amount * exchange_rate
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        account_balance = Decimal(
            str(account.balance or 0)
        )

        wallet.balance = (
            wallet_balance - foreign_amount
        ).quantize(
            Decimal("0.000001"),
            rounding=ROUND_HALF_UP
        )

        account.balance = account_balance + kes_amount

        reference = (
            "MQFX" + secrets.token_hex(8).upper()
        )

        forex_transaction = ForexTransaction(
            reference=reference,
            user_id=current_user.id,
            account_id=account.id,
            currency_id=currency.id,
            transaction_type="SELL",
            foreign_amount=foreign_amount,
            exchange_rate=exchange_rate,
            kes_amount=kes_amount,
            status="COMPLETED",
            description=(
                f"Demonstration sale of "
                f"{currency.currency_code}"
            )
        )

        db.session.add(forex_transaction)
        db.session.commit()

        flash(
            "Demonstration Forex sale completed successfully.",
            "success"
        )

        return redirect(
            url_for(
                "main.forex_receipt",
                transaction_id=forex_transaction.id
            )
        )

    except ValueError as error:

        db.session.rollback()

        flash(str(error), "danger")

        return redirect(url_for("main.forex_sell"))

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Customer Forex sale failed. User ID: %s",
            current_user.id
        )

        flash(
            "The Forex sale could not be completed. "
            "No changes were saved.",
            "danger"
        )

        return redirect(url_for("main.forex_sell"))


# =====================================================
# CUSTOMER FOREX: TRANSACTION HISTORY
# =====================================================

@main.route("/forex/history", methods=["GET"])
@customer_required
def forex_history():

    transactions = db.session.scalars(
        select(ForexTransaction)
        .where(
            ForexTransaction.user_id == current_user.id
        )
        .order_by(
            ForexTransaction.created_at.desc(),
            ForexTransaction.id.desc()
        )
        .limit(100)
    ).all()

    return render_template(
        "customer/forex_history.html",
        transactions=transactions
    )


# =====================================================
# CUSTOMER FOREX: TRANSACTION RECEIPT
# =====================================================

@main.route(
    "/forex/receipt/<int:transaction_id>",
    methods=["GET"]
)
@customer_required
def forex_receipt(transaction_id):

    transaction = db.session.scalar(
        select(ForexTransaction)
        .where(
            ForexTransaction.id == transaction_id,
            ForexTransaction.user_id == current_user.id
        )
    )

    if transaction is None:
        abort(404)

    return render_template(
        "customer/forex_receipt.html",
        transaction=transaction
    )

    # =====================================================
# ADMIN: WALLET MANAGEMENT
# =====================================================

@main.route("/admin/wallets", methods=["GET"])
@admin_required
def admin_wallets():

    search = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "").upper()

    # -------------------------------------------------
    # BASE QUERY
    # -------------------------------------------------

    query = (
        select(MobileWallet, User, CustomerProfile)
        .join(User, MobileWallet.user_id == User.id)
        .outerjoin(
            CustomerProfile,
            CustomerProfile.user_id == User.id
        )
    )

    # -------------------------------------------------
    # SEARCH
    # -------------------------------------------------

    if search:

        search_pattern = f"%{search}%"

        search_conditions = [
            User.username.ilike(search_pattern),
            User.email.ilike(search_pattern),
            MobileWallet.phone_number.ilike(search_pattern)
        ]

        search_conditions.append(
            CustomerProfile.full_name.ilike(search_pattern)
        )

        search_conditions.append(
            CustomerProfile.phone.ilike(search_pattern)
        )

        if search.isdigit():
            search_conditions.append(
                MobileWallet.id == int(search)
            )

        query = query.where(or_(*search_conditions))

    # -------------------------------------------------
    # STATUS FILTER
    # -------------------------------------------------

    allowed_statuses = [
        "ACTIVE",
        "SUSPENDED",
        "CLOSED"
    ]

    if status_filter in allowed_statuses:

        query = query.where(
            MobileWallet.status == status_filter
        )

    else:
        status_filter = ""

    # -------------------------------------------------
    # FETCH WALLET RECORDS
    # -------------------------------------------------

    wallet_records = db.session.execute(
        query.order_by(MobileWallet.created_at.desc())
    ).all()

    # -------------------------------------------------
    # DASHBOARD STATISTICS
    # -------------------------------------------------

    total_wallets = db.session.scalar(
        select(func.count(MobileWallet.id))
    ) or 0

    active_wallets = db.session.scalar(
        select(func.count(MobileWallet.id))
        .where(MobileWallet.status == "ACTIVE")
    ) or 0

    suspended_wallets = db.session.scalar(
        select(func.count(MobileWallet.id))
        .where(MobileWallet.status == "SUSPENDED")
    ) or 0

    closed_wallets = db.session.scalar(
        select(func.count(MobileWallet.id))
        .where(MobileWallet.status == "CLOSED")
    ) or 0

    # -------------------------------------------------
    # RENDER WALLET MANAGEMENT PAGE
    # -------------------------------------------------

    return render_template(
        "admin/wallets.html",
        wallet_records=wallet_records,
        total_wallets=total_wallets,
        active_wallets=active_wallets,
        suspended_wallets=suspended_wallets,
        closed_wallets=closed_wallets,
        search=search,
        status_filter=status_filter
    )
    # =====================================================
# ADMIN: WALLET MANAGEMENT ACTIONS
# =====================================================

def process_wallet_admin_action(wallet_id, action):

    wallet = db.session.get(MobileWallet, wallet_id)

    if wallet is None:
        abort(404)

    reason = request.form.get("reason", "").strip()

    if not reason or len(reason) > 500:

        flash(
            "Please provide a valid reason (maximum 500 characters).",
            "danger"
        )

        return redirect(url_for("main.admin_wallets"))

    # ---------------------------------------------
    # VALIDATE CURRENT WALLET STATUS
    # ---------------------------------------------

    if action == "SUSPENDED":

        if wallet.status != "ACTIVE":

            flash(
                "Only active wallets can be suspended.",
                "warning"
            )

            return redirect(url_for("main.admin_wallets"))

        new_status = "SUSPENDED"
        action_label = "suspended"

    elif action == "REACTIVATED":

        if wallet.status != "SUSPENDED":

            flash(
                "Only suspended wallets can be reactivated.",
                "warning"
            )

            return redirect(url_for("main.admin_wallets"))

        new_status = "ACTIVE"
        action_label = "reactivated"

    elif action == "CLOSED":

        if wallet.status not in ["ACTIVE", "SUSPENDED"]:

            flash(
                "This wallet is already closed.",
                "warning"
            )

            return redirect(url_for("main.admin_wallets"))

        if (wallet.balance or Decimal("0.00")) != Decimal("0.00"):

            flash(
                "This wallet cannot be closed because it has "
                "an outstanding balance.",
                "danger"
            )

            return redirect(url_for("main.admin_wallets"))

        new_status = "CLOSED"
        action_label = "closed"

    else:
        abort(400)

    # ---------------------------------------------
    # SAVE STATUS, AUDIT AND NOTIFICATION
    # ---------------------------------------------

    try:

        wallet.status = new_status

        audit = WalletAuditLog(
            wallet_id=wallet.id,
            admin_user_id=current_user.id,
            action=action,
            reason=reason
        )

        notification = Notification(
            user_id=wallet.user_id,
            message=(
                f"Your mobile wallet ({wallet.phone_number}) "
                f"has been {action_label} by the administrator. "
                f"Reason: {reason}"
            )
        )

        db.session.add(audit)
        db.session.add(notification)

        db.session.commit()

        flash(
            f"Wallet #{wallet.id} {action_label} successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Wallet administration action failed. "
            "Wallet ID: %s, Action: %s",
            wallet_id,
            action
        )

        flash(
            "The wallet action could not be completed. "
            "No changes were saved.",
            "danger"
        )

    return redirect(url_for("main.admin_wallets"))


# =====================================================
# ADMIN: SUSPEND WALLET
# =====================================================

@main.route(
    "/admin/wallets/<int:wallet_id>/suspend",
    methods=["POST"]
)
@admin_required
def suspend_wallet(wallet_id):

    return process_wallet_admin_action(
        wallet_id,
        "SUSPENDED"
    )


# =====================================================
# ADMIN: REACTIVATE WALLET
# =====================================================

@main.route(
    "/admin/wallets/<int:wallet_id>/reactivate",
    methods=["POST"]
)
@admin_required
def reactivate_wallet(wallet_id):

    return process_wallet_admin_action(
        wallet_id,
        "REACTIVATED"
    )


# =====================================================
# ADMIN: CLOSE WALLET
# =====================================================

@main.route(
    "/admin/wallets/<int:wallet_id>/close",
    methods=["POST"]
)
@admin_required
def close_wallet(wallet_id):

    return process_wallet_admin_action(
        wallet_id,
        "CLOSED"
    )
# =====================================================
# CUSTOMER: SIMULATED LOAN REPAYMENT
# =====================================================

@main.route(
    "/loans/<int:loan_id>/repay",
    methods=["POST"]
)
@customer_required
def repay_loan(loan_id):

    loan = db.session.scalar(
        select(Loan).where(
            Loan.id == loan_id,
            Loan.user_id == current_user.id
        )
    )

    if loan is None:
        abort(404)

    if loan.status != "APPROVED":

        flash(
            "Only approved loans can receive repayments.",
            "warning"
        )

        return redirect(url_for("main.customer_loans"))

    account = db.session.scalar(
        select(BankAccount).where(
            BankAccount.id == loan.account_id,
            BankAccount.user_id == current_user.id
        )
    )

    if account is None:
        abort(404)

    if account.status != "ACTIVE":

        flash(
            "The linked account is not active.",
            "danger"
        )

        return redirect(url_for("main.customer_loans"))

    raw_amount = request.form.get("amount", "").strip()

    try:

        amount = Decimal(raw_amount)

        if not amount.is_finite():
            raise InvalidOperation

        amount = amount.quantize(Decimal("0.01"))

    except (InvalidOperation, ValueError):

        flash(
            "Enter a valid repayment amount.",
            "danger"
        )

        return redirect(url_for("main.customer_loans"))

    if amount <= Decimal("0.00"):

        flash(
            "Repayment must be greater than zero.",
            "danger"
        )

        return redirect(url_for("main.customer_loans"))

    if amount > loan.outstanding_balance:

        flash(
            "Repayment cannot exceed the outstanding loan balance.",
            "danger"
        )

        return redirect(url_for("main.customer_loans"))

    if amount > account.balance:

        flash(
            "Insufficient account balance for this repayment.",
            "danger"
        )

        return redirect(url_for("main.customer_loans"))

    try:

        account.balance -= amount
        loan.outstanding_balance -= amount

        transaction = Transaction(
            reference="MQL" + secrets.token_hex(8).upper(),
            sender_account_id=account.id,
            recipient_account_id=None,
            transaction_type="LOAN_REPAYMENT",
            amount=amount,
            status="COMPLETED",
            description=f"Simulated repayment for loan #{loan.id}."
        )

        db.session.add(transaction)

        if loan.outstanding_balance == Decimal("0.00"):
            loan.status = "COMPLETED"

        notification = Notification(
            user_id=current_user.id,
            message=(
                f"Your simulated loan repayment of "
                f"KES {amount:,.2f} has been recorded."
            )
        )

        db.session.add(notification)
        db.session.commit()

        flash(
            "Loan repayment recorded successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        flash(
            "Loan repayment could not be processed.",
            "danger"
        )

    return redirect(url_for("main.customer_loans"))
# =====================================================
# CUSTOMER SUPPORT CASE SUBMISSION
# =====================================================

@main.route("/support/new", methods=["GET", "POST"])
@customer_required
def create_support_ticket():

    form = SupportTicketForm()

    if form.validate_on_submit():

        ticket = SupportTicket(
            user_id=current_user.id,
            category=form.category.data,
            subject=form.subject.data.strip(),
            message=form.message.data.strip(),
            transaction_reference=(
                form.transaction_reference.data.strip()
                if form.transaction_reference.data
                else None
            ),
            status="OPEN"
        )

        db.session.add(ticket)
        db.session.commit()

        flash(
            "Your support case has been submitted successfully. "
            "Our customer service team will review it.",
            "success"
        )

        return redirect(url_for("main.my_support_tickets"))

    return render_template(
        "customer/support_new.html",
        form=form
    )


# =====================================================
# CUSTOMER SUPPORT TICKET HISTORY
# =====================================================

@main.route("/support/my-cases")
@customer_required
def my_support_tickets():

    tickets = SupportTicket.query.filter_by(
        user_id=current_user.id
    ).order_by(
        SupportTicket.created_at.desc()
    ).all()

    return render_template(
        "customer/support_tickets.html",
        tickets=tickets
    )
    # =========================================================
# CUSTOMER SUPPORT CASE CONVERSATION
# =========================================================

@main.route("/support/my-cases/<int:ticket_id>", methods=["GET", "POST"])
@customer_required
def customer_support_ticket_detail(ticket_id):

    ticket = SupportTicket.query.filter_by(
        id=ticket_id,
        user_id=current_user.id
    ).first_or_404()

    if request.method == "POST":

        message_text = request.form.get("message", "").strip()

        if ticket.status == "CLOSED":
            flash("This case is closed. Please submit a new case.", "warning")

        elif not message_text:
            flash("Please enter a message.", "warning")

        elif len(message_text) > 5000:
            flash("Message cannot exceed 5,000 characters.", "danger")

        else:
            new_message = SupportMessage(
                ticket_id=ticket.id,
                sender_id=current_user.id,
                sender_role="CUSTOMER",
                message=message_text
            )

            db.session.add(new_message)

            if ticket.status == "RESOLVED":
                ticket.status = "OPEN"

            elif ticket.status == "AWAITING_CUSTOMER":
                ticket.status = "IN_PROGRESS"

            try:
                db.session.commit()

                flash("Your message has been sent successfully.", "success")

                return redirect(url_for(
                    "main.customer_support_ticket_detail",
                    ticket_id=ticket.id
                ))

            except Exception:
                db.session.rollback()
                flash("Unable to send your message.", "danger")

    messages = SupportMessage.query.filter_by(
        ticket_id=ticket.id
    ).order_by(
        SupportMessage.created_at.asc()
    ).all()

    return render_template(
        "customer/support_ticket_detail.html",
        ticket=ticket,
        messages=messages
    )
    # =====================================================
# ADMIN SUPPORT CASE INBOX
# =====================================================

@main.route("/admin/support-cases")
@admin_required
def admin_support_tickets():

    cases = db.session.query(
        SupportTicket,
        User
    ).join(
        User,
        SupportTicket.user_id == User.id
    ).order_by(
        SupportTicket.created_at.desc()
    ).all()

    return render_template(
        "admin/support_tickets.html",
        cases=cases
    )
# =========================================================
# ADMINISTRATOR SUPPORT CASE DETAIL & INVESTIGATION
# =========================================================

@main.route("/admin/support-cases/<int:ticket_id>", methods=["GET", "POST"])
@admin_required
def admin_support_ticket_detail(ticket_id):

    ticket = SupportTicket.query.get_or_404(ticket_id)

    customer = User.query.get_or_404(ticket.user_id)

    allowed_statuses = [
        "OPEN",
        "IN_PROGRESS",
        "AWAITING_CUSTOMER",
        "RESOLVED",
        "CLOSED"
    ]

        # =====================================================
    # SUPPORT CASE RESPONSE, STATUS, NOTES AND AUDIT
    # =====================================================

    if request.method == "POST":

        response = request.form.get(
            "admin_response", ""
        ).strip()

        new_status = request.form.get(
            "status", ticket.status
        ).strip()

        internal_note = request.form.get(
            "internal_note", ""
        ).strip()

        # Validate status
        if new_status not in allowed_statuses:

            flash("Invalid case status selected.", "danger")

            return redirect(url_for(
                "main.admin_support_ticket_detail",
                ticket_id=ticket.id
            ))

        # Validate message and note lengths
        if len(response) > 5000 or len(internal_note) > 5000:

            flash(
                "Your response or internal note is too long.",
                "danger"
            )

            return redirect(url_for(
                "main.admin_support_ticket_detail",
                ticket_id=ticket.id
            ))

        old_status = ticket.status

        status_changed = new_status != old_status

        if not response and not internal_note and not status_changed:

            flash(
                "Please enter a response, an internal note, "
                "or change the case status.",
                "warning"
            )

            return redirect(url_for(
                "main.admin_support_ticket_detail",
                ticket_id=ticket.id
            ))

        try:

            # ---------------------------------------------
            # 1. SAVE CUSTOMER-FACING ADMIN RESPONSE
            # ---------------------------------------------

            if response:

                admin_message = SupportMessage(
                    ticket_id=ticket.id,
                    sender_id=current_user.id,
                    sender_role="ADMIN",
                    message=response
                )

                db.session.add(admin_message)

                ticket.admin_response = response

                db.session.add(
                    SupportAuditLog(
                        ticket_id=ticket.id,
                        admin_user_id=current_user.id,
                        action="ADMIN_RESPONSE",
                        details="Administrator submitted a customer-facing response."
                    )
                )

            # ---------------------------------------------
            # 2. UPDATE CASE STATUS
            # ---------------------------------------------

            if status_changed:

                ticket.status = new_status

                db.session.add(
                    SupportAuditLog(
                        ticket_id=ticket.id,
                        admin_user_id=current_user.id,
                        action="STATUS_CHANGED",
                        details=(
                            f"Case status changed from "
                            f"{old_status} to {new_status}."
                        )
                    )
                )

            # ---------------------------------------------
            # 3. SAVE PRIVATE INVESTIGATION NOTE
            # ---------------------------------------------

            if internal_note:

                private_note = SupportInternalNote(
                    ticket_id=ticket.id,
                    admin_user_id=current_user.id,
                    note=internal_note
                )

                db.session.add(private_note)

                db.session.add(
                    SupportAuditLog(
                        ticket_id=ticket.id,
                        admin_user_id=current_user.id,
                        action="INTERNAL_NOTE_ADDED",
                        details="Administrator added a private investigation note."
                    )
                )

            # ---------------------------------------------
            # 4. NOTIFY CUSTOMER ONLY OF PUBLIC UPDATES
            # ---------------------------------------------

            if response or status_changed:

                notification_message = (
                    f"Update on support case #{ticket.id}: "
                    f"Status is now "
                    f"{new_status.replace('_', ' ').title()}."
                )

                if response:

                    notification_message += (
                        f" Administrator response: {response}"
                    )

                notification = Notification(
                    user_id=customer.id,
                    message=notification_message
                )

                db.session.add(notification)

            # ---------------------------------------------
            # 5. SAVE ALL CHANGES
            # ---------------------------------------------

            db.session.commit()

            flash(
                "Support case updated successfully.",
                "success"
            )

        except Exception:

            db.session.rollback()

            flash(
                "An error occurred while updating the support case.",
                "danger"
            )

        return redirect(url_for(
            "main.admin_support_ticket_detail",
            ticket_id=ticket.id
        ))
    # =====================================================
    # 1. CUSTOMER INFORMATION
    # =====================================================

    customer_profile = customer.profile

    # =====================================================
    # 2. CUSTOMER BANK ACCOUNTS
    # =====================================================

    customer_accounts = BankAccount.query.filter_by(
        user_id=customer.id
    ).order_by(
        BankAccount.created_at.desc()
    ).all()

    account_ids = [
        account.id for account in customer_accounts
    ]

    # =====================================================
    # 3. CUSTOMER MOBILE WALLET
    # =====================================================

    customer_wallet = MobileWallet.query.filter_by(
        user_id=customer.id
    ).first()

    wallet_id = (
        customer_wallet.id if customer_wallet else None
    )

    # =====================================================
    # 4. CUSTOMER TRANSACTION HISTORY
    # =====================================================

    transaction_filters = []

    if account_ids:

        transaction_filters.extend([
            Transaction.sender_account_id.in_(account_ids),
            Transaction.recipient_account_id.in_(account_ids)
        ])

    if wallet_id:

        transaction_filters.extend([
            Transaction.sender_wallet_id == wallet_id,
            Transaction.recipient_wallet_id == wallet_id
        ])

    if transaction_filters:

        customer_transactions = Transaction.query.filter(
            or_(*transaction_filters)
        ).order_by(
            Transaction.created_at.desc()
        ).limit(30).all()

    else:

        customer_transactions = []

    # =====================================================
    # 5. CUSTOMER LOAN INFORMATION
    # =====================================================

    customer_loans = Loan.query.filter_by(
        user_id=customer.id
    ).order_by(
        Loan.application_date.desc()
    ).all()

    # =====================================================
    # 6. ACCOUNT MANAGEMENT AUDIT HISTORY
    # =====================================================

    customer_audit_logs = AccountAuditLog.query.filter(
        AccountAuditLog.account_id.in_(account_ids)
    ).order_by(
        AccountAuditLog.created_at.desc()
    ).limit(20).all() if account_ids else []

        # =====================================================
    # 7. SUPPORT CASE CONVERSATION
    # =====================================================

    messages = SupportMessage.query.filter_by(
        ticket_id=ticket.id
    ).order_by(
        SupportMessage.created_at.asc()
    ).all()

    # =====================================================
    # 8. PRIVATE INVESTIGATION NOTES
    # =====================================================

    internal_notes = SupportInternalNote.query.filter_by(
        ticket_id=ticket.id
    ).order_by(
        SupportInternalNote.created_at.desc()
    ).all()

    # =====================================================
    # 9. SUPPORT ADMINISTRATOR AUDIT HISTORY
    # =====================================================

    support_audit_logs = SupportAuditLog.query.filter_by(
        ticket_id=ticket.id
    ).order_by(
        SupportAuditLog.created_at.desc()
    ).all()

    # =====================================================
    # DISPLAY INVESTIGATION WORKSPACE
    # =====================================================

    return render_template(
        "admin/support_ticket_detail.html",
        ticket=ticket,
        customer=customer,
        customer_profile=customer_profile,
        customer_accounts=customer_accounts,
        customer_wallet=customer_wallet,
        customer_transactions=customer_transactions,
        customer_loans=customer_loans,
        customer_audit_logs=customer_audit_logs,
        allowed_statuses=allowed_statuses,
        messages=messages,
        internal_notes=internal_notes,
        support_audit_logs=support_audit_logs
    )
