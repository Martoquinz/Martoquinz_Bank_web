import secrets
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from zoneinfo import ZoneInfo

from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, or_, select

from app import db
from app.forms import (AccountApplicationForm, LoanApplicationForm, LoginForm,
                       RegistrationForm, SupportTicketForm)
from app.models import (AccountAuditLog, BankAccount, BankCard,
                        CustomerProfile, Loan, MobileWallet, Notification,
                        SupportAuditLog, SupportInternalNote, SupportMessage,
                        SupportTicket, Transaction, User)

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
# CUSTOMER: APPLY FOR NEW ACCOUNT
# =====================================================

@main.route("/accounts/apply", methods=["GET", "POST"])
@customer_required
def apply_account():

    form = AccountApplicationForm()

    if form.validate_on_submit():

        account_type = form.account_type.data.lower()

        minimum_deposit = ACCOUNT_MINIMUM_DEPOSITS.get(
            account_type
        )

        if minimum_deposit is None:

            flash(
                "Invalid account type selected.",
                "danger"
            )

            return redirect(url_for("main.apply_account"))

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
            db.session.commit()

            flash(
                f"Your {account_type.title()} account application "
                f"has been created. Please complete the mandatory "
                f"opening deposit of KES {minimum_deposit:,.2f}.",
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

    # VALIDATE DEPOSIT AMOUNT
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

    # PROCESS OPENING DEPOSIT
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

        if account.balance >= account.minimum_opening_deposit:

            account.opening_deposit_received = True
            account.status = "AWAITING_APPROVAL"

            notification_message = (
                f"Your opening deposit of KES "
                f"{account.balance:,.2f} has met the minimum "
                f"requirement. Your account is now awaiting "
                f"administrator approval."
            )

        else:

            remaining_amount = (
                account.minimum_opening_deposit - account.balance
            )

            notification_message = (
                f"Your simulated deposit of KES {amount:,.2f} "
                f"was recorded. You need another KES "
                f"{remaining_amount:,.2f} to meet your "
                f"opening deposit requirement."
            )

        notification = Notification(
            user_id=current_user.id,
            message=notification_message
        )

        db.session.add(notification)

        db.session.commit()

        if account.opening_deposit_received:

            flash(
                "Opening deposit requirement met! "
                "Your application is awaiting administrator approval.",
                "success"
            )

        else:

            flash(
                "Deposit recorded successfully. "
                "You still need to complete your minimum opening deposit.",
                "info"
            )

    except Exception:

        db.session.rollback()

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

    return render_template(
        "customer/account_details.html",
        account=account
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

        account.balance = current_balance + amount

        transaction = Transaction(
            reference="MQD" + secrets.token_hex(8).upper(),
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
    notification = Notification(
        user_id=current_user.id,
        message=(
            f"{transaction_type.title()} of KES "
            f"{amount:,.2f} was successfully processed for "
            f"account {account.account_number}."
        )
    )

    try:

        # 7. SAVE BALANCE, TRANSACTION AND NOTIFICATION TOGETHER
        db.session.add(transaction)
        db.session.add(notification)

        db.session.commit()

        flash(
            success_message,
            "success"
        )

    except Exception:

        db.session.rollback()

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

    return render_template(
        "admin/loans.html",
        loans=loans,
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


# =====================================================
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
        "admin/pending_account.html",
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