import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime, timedelta
import calendar

import database, models, auth

app = FastAPI(title="Expense & Income Tracker API")

@app.on_event("startup")
def startup():
    try:
        models.Base.metadata.create_all(bind=database.engine)
    except Exception as e:
        print("Database startup connection error:", e)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Schemas ---
class UserAuth(BaseModel):
    email: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class IncomeCreate(BaseModel):
    head_name: str
    amount: float
    payment_mode: Optional[str] = "cash"

class IncomeResponse(BaseModel):
    id: int
    head_name: str
    amount: float
    payment_mode: str
    created_at: datetime
    class Config:
        orm_mode = True

class ExpenseCreate(BaseModel):
    item_name: str
    amount: float
    payment_mode: Optional[str] = "cash"

class ExpenseResponse(BaseModel):
    id: int
    item_name: str
    amount: float
    payment_mode: str
    status: str
    created_at: datetime
    class Config:
        orm_mode = True

class LoanCreate(BaseModel):
    person_name: str
    amount: float
    loan_type: str  # 'given' or 'taken'

class LoanResponse(BaseModel):
    id: int
    person_name: str
    amount: float
    loan_type: str
    status: str
    created_at: datetime
    class Config:
        orm_mode = True

class SavingsCreate(BaseModel):
    txn_type: str  # 'deposit' or 'withdrawal'
    amount: float
    note: Optional[str] = ""

class SavingsResponse(BaseModel):
    id: int
    txn_type: str
    amount: float
    note: str
    status: str
    created_at: datetime
    class Config:
        orm_mode = True

# --- Balance Helpers ---
def calculate_savings_pot(db: Session, user_id: int) -> float:
    savings = db.query(models.Savings).filter(models.Savings.user_id == user_id).all()
    total_deposits = sum(s.amount for s in savings if s.txn_type == "deposit")
    total_pending_withdrawals = sum(s.amount for s in savings if s.txn_type == "withdrawal" and s.status == "pending")
    return total_deposits - total_pending_withdrawals

def calculate_balance(db: Session, user_id: int) -> float:
    incomes = db.query(models.Income).filter(models.Income.user_id == user_id).all()
    expenses = db.query(models.Expense).filter(models.Expense.user_id == user_id).all()
    loans = db.query(models.Loan).filter(models.Loan.user_id == user_id).all()
    savings = db.query(models.Savings).filter(models.Savings.user_id == user_id).all()

    total_income = sum(i.amount for i in incomes)
    total_cash_expense = sum(e.amount for e in expenses if e.payment_mode == "cash")
    total_cleared_credit_expense = sum(e.amount for e in expenses if e.payment_mode == "credit" and e.status == "cleared")
    total_given_pending = sum(l.amount for l in loans if l.loan_type == "given" and l.status == "pending")
    total_taken_pending = sum(l.amount for l in loans if l.loan_type == "taken" and l.status == "pending")
    total_deposits = sum(s.amount for s in savings if s.txn_type == "deposit")
    total_pending_withdrawals = sum(s.amount for s in savings if s.txn_type == "withdrawal" and s.status == "pending")

    return (
        total_income
        - total_cash_expense
        - total_cleared_credit_expense
        - total_given_pending
        + total_taken_pending
        - total_deposits
        + total_pending_withdrawals
    )

# --- Auth ---
@app.get("/")
@app.get("/api")
def root():
    return {"status": "ok"}

@app.post("/api/signup", response_model=Token)
def signup(user_data: UserAuth, db: Session = Depends(database.get_db)):
    db_user = db.query(models.User).filter(models.User.email == user_data.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    hashed_pwd = auth.get_password_hash(user_data.password)
    new_user = models.User(email=user_data.email, password_hash=hashed_pwd)
    db.add(new_user)
    db.commit()

    access_token = auth.create_access_token(data={"sub": new_user.email})
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/api/login", response_model=Token)
def login(user_data: UserAuth, db: Session = Depends(database.get_db)):
    user = db.query(models.User).filter(models.User.email == user_data.email).first()
    if not user or not auth.verify_password(user_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect email or password")

    access_token = auth.create_access_token(data={"sub": user.email})
    return {"access_token": access_token, "token_type": "bearer"}

# --- Balance ---
@app.get("/api/balance")
def get_balance(current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    return {"balance": calculate_balance(db, current_user.id)}

# --- Incomes ---
@app.post("/api/incomes", response_model=IncomeResponse)
def create_income(income: IncomeCreate, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    db_income = models.Income(head_name=income.head_name, amount=income.amount, payment_mode=income.payment_mode, user_id=current_user.id)
    db.add(db_income)
    db.commit()
    db.refresh(db_income)
    return db_income

@app.get("/api/incomes", response_model=List[IncomeResponse])
def get_incomes(current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    return db.query(models.Income).filter(models.Income.user_id == current_user.id).all()

# --- Expenses ---
@app.post("/api/expenses", response_model=ExpenseResponse)
def create_expense(expense: ExpenseCreate, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    if expense.payment_mode == "cash":
        balance = calculate_balance(db, current_user.id)
        if expense.amount > balance:
            raise HTTPException(status_code=400, detail="Insufficient balance for this expense")
        expense_status = "paid"
    else:
        expense_status = "pending"

    db_expense = models.Expense(item_name=expense.item_name, amount=expense.amount, payment_mode=expense.payment_mode, status=expense_status, user_id=current_user.id)
    db.add(db_expense)
    db.commit()
    db.refresh(db_expense)
    return db_expense

@app.get("/api/expenses", response_model=List[ExpenseResponse])
def get_expenses(current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    return db.query(models.Expense).filter(models.Expense.user_id == current_user.id).all()

@app.put("/api/expenses/{expense_id}/clear")
def clear_expense(expense_id: int, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    expense = db.query(models.Expense).filter(models.Expense.id == expense_id, models.Expense.user_id == current_user.id).first()
    if not expense:
        raise HTTPException(status_code=404, detail="Expense not found")
    if expense.payment_mode != "credit" or expense.status != "pending":
        raise HTTPException(status_code=400, detail="Only pending credit expenses can be cleared")

    balance = calculate_balance(db, current_user.id)
    if expense.amount > balance:
        raise HTTPException(status_code=400, detail="Insufficient balance to clear this liability")

    expense.status = "cleared"
    db.commit()
    return {"status": "success"}

# --- Loans ---
@app.post("/api/loans", response_model=LoanResponse)
def create_loan(loan: LoanCreate, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    if loan.loan_type == "given":
        balance = calculate_balance(db, current_user.id)
        if loan.amount > balance:
            raise HTTPException(status_code=400, detail="Insufficient balance to give this loan")

    db_loan = models.Loan(person_name=loan.person_name, amount=loan.amount, loan_type=loan.loan_type, user_id=current_user.id)
    db.add(db_loan)
    db.commit()
    db.refresh(db_loan)
    return db_loan

@app.get("/api/loans", response_model=List[LoanResponse])
def get_loans(current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    return db.query(models.Loan).filter(models.Loan.user_id == current_user.id).all()

@app.put("/api/loans/{loan_id}/settle")
def settle_loan(loan_id: int, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    loan = db.query(models.Loan).filter(models.Loan.id == loan_id, models.Loan.user_id == current_user.id).first()
    if not loan:
        raise HTTPException(status_code=404, detail="Loan record not found")

    if loan.loan_type == "taken":
        balance = calculate_balance(db, current_user.id)
        if loan.amount > balance:
            raise HTTPException(status_code=400, detail="Insufficient balance to repay this loan")

    loan.status = "settled"
    db.commit()
    return {"status": "success"}

# --- Savings ---
@app.post("/api/savings", response_model=SavingsResponse)
def create_savings_txn(txn: SavingsCreate, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    if txn.txn_type == "deposit":
        balance = calculate_balance(db, current_user.id)
        if txn.amount > balance:
            raise HTTPException(status_code=400, detail="Insufficient balance to save this amount")
        txn_status = "cleared"
    elif txn.txn_type == "withdrawal":
        pot = calculate_savings_pot(db, current_user.id)
        if txn.amount > pot:
            raise HTTPException(status_code=400, detail="Insufficient savings balance to withdraw this amount")
        txn_status = "pending"  # you now owe this amount back to savings
    else:
        raise HTTPException(status_code=400, detail="txn_type must be 'deposit' or 'withdrawal'")

    db_txn = models.Savings(txn_type=txn.txn_type, amount=txn.amount, note=txn.note or "", status=txn_status, user_id=current_user.id)
    db.add(db_txn)
    db.commit()
    db.refresh(db_txn)
    return db_txn

@app.get("/api/savings", response_model=List[SavingsResponse])
def get_savings(current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    return db.query(models.Savings).filter(models.Savings.user_id == current_user.id).order_by(models.Savings.created_at.desc()).all()

@app.put("/api/savings/{txn_id}/redeposit")
def redeposit_savings(txn_id: int, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    txn = db.query(models.Savings).filter(models.Savings.id == txn_id, models.Savings.user_id == current_user.id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Savings record not found")
    if txn.txn_type != "withdrawal" or txn.status != "pending":
        raise HTTPException(status_code=400, detail="Only pending withdrawals can be redeposited")

    balance = calculate_balance(db, current_user.id)
    if txn.amount > balance:
        raise HTTPException(status_code=400, detail="Insufficient balance to redeposit this amount")

    txn.status = "cleared"
    db.commit()
    return {"status": "success"}

@app.get("/api/savings/summary")
def savings_summary(current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    now = datetime.utcnow()
    month_start = datetime(now.year, now.month, 1)
    last_day = calendar.monthrange(now.year, now.month)[1]
    month_end = datetime(now.year, now.month, last_day, 23, 59, 59)

    incomes_this_month = db.query(models.Income).filter(
        models.Income.user_id == current_user.id,
        models.Income.created_at >= month_start,
        models.Income.created_at <= month_end
    ).all()

    deposits_this_month = db.query(models.Savings).filter(
        models.Savings.user_id == current_user.id,
        models.Savings.txn_type == "deposit",
        models.Savings.created_at >= month_start,
        models.Savings.created_at <= month_end
    ).all()

    total_income = sum(i.amount for i in incomes_this_month)
    total_saved = sum(s.amount for s in deposits_this_month)
    percentage = (total_saved / total_income * 100) if total_income > 0 else 0

    return {
        "month_start": month_start.isoformat(),
        "month_end": month_end.isoformat(),
        "total_income_this_month": total_income,
        "total_saved_this_month": total_saved,
        "savings_percentage": round(percentage, 2),
        "savings_pot_balance": calculate_savings_pot(db, current_user.id)
    }

@app.get("/api/savings/monthly-report")
def savings_monthly_report(months: int = 6, current_user: models.User = Depends(auth.get_current_user), db: Session = Depends(database.get_db)):
    now = datetime.utcnow()
    report = []

    year = now.year
    month = now.month

    for _ in range(months):
        month_start = datetime(year, month, 1)
        last_day = calendar.monthrange(year, month)[1]
        month_end = datetime(year, month, last_day, 23, 59, 59)

        incomes_this_month = db.query(models.Income).filter(
            models.Income.user_id == current_user.id,
            models.Income.created_at >= month_start,
            models.Income.created_at <= month_end
        ).all()

        savings_this_month = db.query(models.Savings).filter(
            models.Savings.user_id == current_user.id,
            models.Savings.created_at >= month_start,
            models.Savings.created_at <= month_end
        ).all()

        total_income = sum(i.amount for i in incomes_this_month)
        total_deposits = sum(s.amount for s in savings_this_month if s.txn_type == "deposit")
        total_withdrawals = sum(s.amount for s in savings_this_month if s.txn_type == "withdrawal")
        net_savings = total_deposits - total_withdrawals

        percentage = (net_savings / total_income * 100) if total_income > 0 else 0

        report.append({
            "month_label": month_start.strftime("%B %Y"),
            "total_income": total_income,
            "net_savings": net_savings,
            "savings_percentage": round(percentage, 2)
        })

        month -= 1
        if month == 0:
            month = 12
            year -= 1

    return report