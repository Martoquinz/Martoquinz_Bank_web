import re

from flask_wtf import FlaskForm
from wtforms import (DecimalField, PasswordField, SelectField, StringField,
                     SubmitField, TextAreaField)
from wtforms.validators import (DataRequired, Email, EqualTo, Length,
                                NumberRange, ValidationError)


class RegistrationForm(FlaskForm):

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(),
            Length(min=3, max=150)
        ]
    )

    national_id = StringField(
        "National ID / Simulation ID",
        validators=[
            DataRequired(message="Identification number is required."),
            Length(min=5, max=30)
        ]
    )

    phone = StringField(
        "Mobile Phone Number",
        validators=[
            DataRequired(message="Mobile number is required."),
            Length(min=10, max=13)
        ]
    )

    username = StringField(
        "Username",
        validators=[
            DataRequired(),
            Length(min=4, max=80)
        ]
    )

    email = StringField(
        "Email Address",
        validators=[
            DataRequired(),
            Email()
        ]
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(min=8)
        ]
    )

    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(),
            EqualTo("password", message="Passwords must match.")
        ]
    )

    submit = SubmitField("Create Account")

    def validate_national_id(self, field):

        identification = field.data.strip().upper()

        # Accept fictional simulation references.
        if not re.fullmatch(r"[A-Z0-9-]{5,30}", identification):
            raise ValidationError(
                "Enter a valid identification reference."
            )

        field.data = identification

    def validate_phone(self, field):

        phone = field.data.strip().replace(" ", "")

        # Accept Kenyan-style mobile formats.
        if not re.fullmatch(
            r"(?:\+254|254|0)7\d{8}",
            phone
        ):
            raise ValidationError(
                "Enter a valid simulated mobile number, "
                "for example 0700000001 or +254700000001."
            )

        # Store numbers consistently in international format.
        if phone.startswith("0"):
            phone = "+254" + phone[1:]

        elif phone.startswith("254"):
            phone = "+" + phone

        field.data = phone


class LoginForm(FlaskForm):

    email = StringField(
        "Email Address",
        validators=[
            DataRequired(),
            Email()
        ]
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired()
        ]
    )

    submit = SubmitField("Login")
# =====================================================
# ACCOUNT APPLICATION FORM
# =====================================================

class AccountApplicationForm(FlaskForm):

    account_ownership = SelectField(
        "Account Ownership",
        choices=[
            ("personal", "Personal Account"),
            ("joint", "Joint Account")
        ],
        validators=[
            DataRequired()
        ]
    )

    account_type = SelectField(
        "Select Account Type",
        choices=[
            ("savings", "Savings Account"),
            ("current", "Current Account"),
            ("normal", "Normal Account")
        ],
        validators=[
            DataRequired()
        ]
    )

    # Additional joint account holders
    joint_member_details = TextAreaField(
        "Additional Account Holders",
        validators=[]
    )

    approval_rule = SelectField(
        "Joint Account Approval Rule",
        choices=[
            ("ONE", "At least one additional holder must approve"),
            ("TWO", "At least two additional holders must approve"),
            ("ALL", "All accepted additional holders must approve")
        ],
        default="ONE",
        validators=[
            DataRequired()
        ]
    )

    submit = SubmitField(
        "Continue to Opening Deposit"
    )
    # =====================================================
# LOAN APPLICATION FORM
# =====================================================

class LoanApplicationForm(FlaskForm):

    account_id = SelectField(
        "Select Bank Account",
        coerce=int,
        validators=[
            DataRequired(message="Please select a bank account.")
        ]
    )

    principal = DecimalField(
        "Loan Amount (KES)",
        places=2,
        validators=[
            DataRequired(message="Enter the loan amount."),
            NumberRange(
                min=1,
                message="Loan amount must be greater than zero."
            )
        ]
    )

    submit = SubmitField("Submit Loan Application")
    # =====================================================
# CUSTOMER SUPPORT / CASE SUBMISSION FORM
# =====================================================

class SupportTicketForm(FlaskForm):

    category = SelectField(
        "Case Category",
        choices=[
            ("ACCOUNT", "Account Issues"),
            ("DEPOSIT", "Deposit Issues"),
            ("WITHDRAWAL", "Withdrawal Issues"),
            ("TRANSFER", "Money Transfer Issues"),
            ("MOBILE_WALLET", "Mobile Wallet Issues"),
            ("LOAN", "Loan Issues"),
            ("CARD", "Bank Card Issues"),
            ("PERSONAL_DETAILS", "Customer Information Correction"),
            ("OTHER", "Other Banking Issues")
        ],
        validators=[
            DataRequired(message="Please select a case category.")
        ]
    )

    subject = StringField(
        "Subject",
        validators=[
            DataRequired(message="Please enter a subject."),
            Length(min=5, max=200)
        ]
    )

    message = TextAreaField(
        "Explain Your Issue",
        validators=[
            DataRequired(message="Please explain your issue."),
            Length(min=10, max=3000)
        ]
    )

    transaction_reference = StringField(
        "Transaction Reference (Optional)",
        validators=[
            Length(max=100)
        ]
    )

    submit = SubmitField("Submit Support Case")
    # =========================================================
# BANK CARD APPLICATION FORM
# =========================================================

class BankCardApplicationForm(FlaskForm):

    account_id = SelectField(
        "Select Bank Account",
        coerce=int,
        validators=[DataRequired()]
    )

    card_type = SelectField(
        "Card Type",
        choices=[
            ("DEBIT", "Debit Card"),
            ("CREDIT", "Credit Card")
        ],
        validators=[DataRequired()]
    )

    submit = SubmitField("Submit Card Application")
    