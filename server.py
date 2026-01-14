from fastapi import FastAPI, APIRouter, HTTPException, Depends, status, UploadFile, File
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext
from jose import JWTError, jwt
import qrcode
import io
import base64
from PIL import Image
from enum import Enum
# from emergentintegrations.llm.chat import LlmChat, UserMessage
import asyncio
from email_service import email_service
import aiofiles
import shutil

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# Create uploads directory
UPLOAD_DIR = ROOT_DIR / "uploads" / "photos"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Security setup
SECRET_KEY = os.environ.get("SECRET_KEY", "lift-cmms-secret-key-2024")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 1440  # 24 hours
EMERGENT_LLM_KEY = os.environ.get("EMERGENT_LLM_KEY")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()

# Create the main app
app = FastAPI(title="CMMS Lift Maintenance System", version="1.0.0")
api_router = APIRouter(prefix="/api")

# Enums
class UserRole(str, Enum):
    ADMIN = "admin"
    TECHNICIAN = "technician"
    CUSTOMER = "customer"

class WorkOrderStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress" 
    COMPLETED = "completed"
    CANCELLED = "cancelled"

class LiftStatus(str, Enum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    BROKEN = "broken"
    INACTIVE = "inactive"

class MaintenanceType(str, Enum):
    PREVENTIVE = "preventive"
    CORRECTIVE = "corrective"
    EMERGENCY = "emergency"

# Models
class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    email: EmailStr
    name: str
    role: UserRole
    phone: Optional[str] = None
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str
    role: UserRole
    phone: Optional[str] = None

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str
    user: User

class Lift(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    location: str
    building: str
    floor_range: str  # e.g., "B1-15F"
    capacity: int  # kg
    brand: str
    model: str
    serial_number: str
    installation_date: datetime
    last_maintenance: Optional[datetime] = None
    next_maintenance: Optional[datetime] = None
    status: LiftStatus = LiftStatus.ACTIVE
    qr_code: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class LiftCreate(BaseModel):
    name: str
    location: str
    building: str
    floor_range: str
    capacity: int
    brand: str
    model: str
    serial_number: str
    installation_date: datetime

class WorkOrder(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    lift_id: str
    technician_id: Optional[str] = None
    title: str
    description: str
    maintenance_type: MaintenanceType
    status: WorkOrderStatus = WorkOrderStatus.PENDING
    priority: str = "medium"  # low, medium, high, urgent
    scheduled_date: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    estimated_duration: Optional[int] = None  # minutes
    actual_duration: Optional[int] = None  # minutes
    photos_before: List[str] = []
    photos_after: List[str] = []
    required_parts: List[dict] = []  # [{"part_id": "...", "quantity": 2, "consumed": 0}]
    required_tools: List[str] = []  # ["tool_id1", "tool_id2"]
    parts_consumed: List[dict] = []  # [{"part_id": "...", "quantity": 2, "consumed_at": "..."}]
    tools_assigned: List[str] = []  # ["tool_id1", "tool_id2"] - currently assigned
    notes: Optional[str] = None
    created_by: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class WorkOrderCreate(BaseModel):
    lift_id: str
    title: str
    description: str
    maintenance_type: MaintenanceType
    priority: str = "medium"
    scheduled_date: datetime
    estimated_duration: Optional[int] = None
    technician_id: Optional[str] = None

class WorkOrderUpdate(BaseModel):
    status: Optional[WorkOrderStatus] = None
    technician_id: Optional[str] = None
    notes: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    photos_before: Optional[List[str]] = None
    photos_after: Optional[List[str]] = None
    required_parts: Optional[List[dict]] = None
    required_tools: Optional[List[str]] = None

class PreventiveSchedule(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    lift_id: str
    name: str
    description: str
    frequency_type: str  # weekly, monthly, quarterly, yearly
    frequency_value: int
    next_execution: datetime
    last_execution: Optional[datetime] = None
    environment_factor: str = "normal"
    dust_level: str = "low"
    moisture_level: str = "low"
    temperature_factor: str = "normal"
    usage_intensity: str = "medium"
    estimated_duration: int = 120
    is_active: bool = True
    checklist: List[str] = []
    created_by: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class PreventiveScheduleCreate(BaseModel):
    lift_id: str
    name: str
    description: str
    frequency_type: str
    frequency_value: int
    environment_factor: str = "normal"
    dust_level: str = "low"
    moisture_level: str = "low"
    temperature_factor: str = "normal"
    usage_intensity: str = "medium"
    estimated_duration: int = 120
    checklist: List[str] = []

class Notification(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    type: str  # success, warning, reminder, email, info
    title: str
    message: str
    read: bool = False
    related_id: Optional[str] = None  # ID of related object (lift, work_order, etc.)
    related_type: Optional[str] = None  # lift, work_order, schedule, etc.
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class NotificationCreate(BaseModel):
    user_id: str
    type: str
    title: str
    message: str
    related_id: Optional[str] = None
    related_type: Optional[str] = None

class KPIMetrics(BaseModel):
    technician_id: str
    technician_name: str
    total_work_orders: int
    completed_work_orders: int
    avg_response_time: float  # hours
    avg_completion_time: float  # hours
    completion_rate: float  # percentage
    current_workload: int
    last_activity: Optional[datetime] = None

class LiftMaintenanceHistory(BaseModel):
    lift_id: str
    lift_name: str
    total_maintenance: int
    last_maintenance: Optional[datetime] = None
    next_maintenance: Optional[datetime] = None
    avg_maintenance_interval: float  # days
    total_downtime: float  # hours
    maintenance_cost: float
    reliability_score: float  # percentage

class MaintenanceHistory(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    lift_id: str
    work_order_id: Optional[str] = None
    maintenance_type: str
    description: str
    technician_id: Optional[str] = None
    date: datetime
    duration: Optional[int] = None  # minutes
    cost: Optional[float] = None
    parts_replaced: List[str] = []
    notes: Optional[str] = None
    photos: List[str] = []
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class DashboardStats(BaseModel):
    total_lifts: int
    active_lifts: int
    maintenance_lifts: int
    broken_lifts: int
    work_orders_this_month: int
    pending_work_orders: int
    in_progress_work_orders: int
    completed_work_orders: int
    total_technicians: int
    avg_completion_time: float  # hours

class AIMessage(BaseModel):
    message: str

class AIResponse(BaseModel):
    response: str
    context: Optional[str] = None

# Utility functions
def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        token = credentials.credentials
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = await db.users.find_one({"email": email})
    if user is None:
        raise credentials_exception
    return User(**user)

def generate_qr_code(data: str) -> str:
    """Generate QR code and return as base64 string"""
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(data)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    img_buffer = io.BytesIO()
    img.save(img_buffer, format='PNG')
    img_str = base64.b64encode(img_buffer.getvalue()).decode()
    return f"data:image/png;base64,{img_str}"

async def auto_generate_work_orders():
    """Auto-generate work orders from preventive maintenance schedules"""
    try:
        # Get schedules that are due for execution
        now = datetime.now(timezone.utc)
        due_schedules = await db.preventive_schedules.find({
            "is_active": True,
            "next_execution": {"$lte": now}
        }).to_list(1000)
        
        for schedule in due_schedules:
            # Create work order from schedule
            work_order_data = {
                "id": str(uuid.uuid4()),
                "lift_id": schedule["lift_id"],
                "title": f"Preventive Maintenance: {schedule['name']}",
                "description": schedule["description"],
                "maintenance_type": "preventive",
                "priority": "medium",
                "status": "pending",
                "scheduled_date": now.isoformat(),
                "estimated_duration": schedule.get("estimated_duration", 120),
                "technician_id": None,  # Unassigned initially
                "created_by": "system",
                "created_at": now.isoformat(),
                "notes": f"Auto-generated from schedule: {schedule['name']}"
            }
            
            # Insert work order
            await db.work_orders.insert_one(work_order_data)
            
            # Calculate next execution date
            frequency_multipliers = {
                "weekly": 7,
                "monthly": 30,
                "quarterly": 90,
                "yearly": 365
            }
            
            environment_factors = {
                "excellent": 1.5,
                "good": 1.2,
                "normal": 1.0,
                "poor": 0.8,
                "harsh": 0.6
            }
            
            base_days = frequency_multipliers.get(schedule["frequency_type"], 30)
            env_factor = environment_factors.get(schedule["environment_factor"], 1.0)
            adjusted_days = int((base_days * schedule["frequency_value"]) * env_factor)
            
            next_execution = now + timedelta(days=adjusted_days)
            
            # Update schedule with next execution date
            await db.preventive_schedules.update_one(
                {"id": schedule["id"]}, 
                {"$set": {"next_execution": next_execution.isoformat()}}
            )
            
            print(f"Auto-generated work order for schedule: {schedule['name']}")
            
        return len(due_schedules)
        
    except Exception as e:
        print(f"Error in auto_generate_work_orders: {e}")
        return 0

# Auth Routes
@api_router.post("/auth/register", response_model=User)
async def register(user_data: UserCreate):
    # Check if user exists
    existing_user = await db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Hash password and create user
    hashed_password = get_password_hash(user_data.password)
    user_dict = user_data.dict()
    del user_dict["password"]
    user_dict["password_hash"] = hashed_password
    
    user = User(**user_dict)
    await db.users.insert_one(user.dict())
    return user

@api_router.post("/auth/login", response_model=Token)
async def login(user_data: UserLogin):
    user = await db.users.find_one({"email": user_data.email})
    if not user or not verify_password(user_data.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user["email"]}, expires_delta=access_token_expires
    )
    
    user_obj = User(**user)
    return Token(access_token=access_token, token_type="bearer", user=user_obj)

@api_router.get("/auth/me", response_model=User)
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    return current_user

# Dashboard Routes
@api_router.get("/dashboard/stats", response_model=DashboardStats)
async def get_dashboard_stats(current_user: User = Depends(get_current_user)):
    # Get current month start
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    
    # Count lifts by status
    lifts_pipeline = [
        {"$group": {"_id": "$status", "count": {"$sum": 1}}}
    ]
    lifts_by_status = await db.lifts.aggregate(lifts_pipeline).to_list(None)
    lifts_count = {item["_id"]: item["count"] for item in lifts_by_status}
    
    # Count work orders
    work_orders_this_month = await db.work_orders.count_documents(
        {"created_at": {"$gte": month_start}}
    )
    
    work_orders_pipeline = [
        {"$group": {"_id": "$status", "count": {"$sum": 1}}}
    ]
    work_orders_by_status = await db.work_orders.aggregate(work_orders_pipeline).to_list(None)
    wo_count = {item["_id"]: item["count"] for item in work_orders_by_status}
    
    # Count technicians
    total_technicians = await db.users.count_documents({"role": "technician"})
    
    # Calculate average completion time
    completed_work_orders = await db.work_orders.find(
        {"status": "completed", "completed_at": {"$exists": True}, "started_at": {"$exists": True}}
    ).to_list(100)
    
    avg_completion_time = 0
    if completed_work_orders:
        total_duration = sum([
            (wo["completed_at"] - wo["started_at"]).total_seconds() / 3600
            for wo in completed_work_orders
            if wo.get("completed_at") and wo.get("started_at")
        ])
        avg_completion_time = total_duration / len(completed_work_orders)
    
    return DashboardStats(
        total_lifts=sum(lifts_count.values()),
        active_lifts=lifts_count.get("active", 0),
        maintenance_lifts=lifts_count.get("maintenance", 0),
        broken_lifts=lifts_count.get("broken", 0),
        work_orders_this_month=work_orders_this_month,
        pending_work_orders=wo_count.get("pending", 0),
        in_progress_work_orders=wo_count.get("in_progress", 0),
        completed_work_orders=wo_count.get("completed", 0),
        total_technicians=total_technicians,
        avg_completion_time=round(avg_completion_time, 2)
    )

# Lift Routes
@api_router.post("/lifts", response_model=Lift)
async def create_lift(lift_data: LiftCreate, current_user: User = Depends(get_current_user)):
    lift = Lift(**lift_data.dict())
    
    # Generate QR code with lift ID
    qr_data = f"LIFT:{lift.id}|{lift.serial_number}"
    lift.qr_code = generate_qr_code(qr_data)
    
    await db.lifts.insert_one(lift.dict())
    return lift

@api_router.get("/lifts", response_model=List[Lift])
async def get_lifts(current_user: User = Depends(get_current_user)):
    lifts = await db.lifts.find().to_list(1000)
    return [Lift(**lift) for lift in lifts]

@api_router.get("/lifts/{lift_id}", response_model=Lift)
async def get_lift(lift_id: str, current_user: User = Depends(get_current_user)):
    lift = await db.lifts.find_one({"id": lift_id})
    if not lift:
        raise HTTPException(status_code=404, detail="Lift not found")
    return Lift(**lift)

@api_router.put("/lifts/{lift_id}", response_model=Lift)
async def update_lift(
    lift_id: str, 
    lift_data: LiftCreate, 
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    lift = await db.lifts.find_one({"id": lift_id})
    if not lift:
        raise HTTPException(status_code=404, detail="Lift not found")
    
    # Update lift data
    update_dict = lift_data.dict()
    update_dict["updated_at"] = datetime.now(timezone.utc).isoformat()
    
    await db.lifts.update_one({"id": lift_id}, {"$set": update_dict})
    
    # Get updated lift
    updated_lift = await db.lifts.find_one({"id": lift_id})
    return Lift(**updated_lift)

@api_router.delete("/lifts/{lift_id}")
async def delete_lift(lift_id: str, current_user: User = Depends(get_current_user)):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    lift = await db.lifts.find_one({"id": lift_id})
    if not lift:
        raise HTTPException(status_code=404, detail="Lift not found")
    
    # Check if there are active work orders for this lift
    active_work_orders = await db.work_orders.find({
        "lift_id": lift_id, 
        "status": {"$in": ["pending", "in_progress"]}
    }).to_list(1)
    
    if active_work_orders:
        raise HTTPException(
            status_code=400, 
            detail="Cannot delete lift with active work orders"
        )
    
    await db.lifts.delete_one({"id": lift_id})
    return {"message": "Lift deleted successfully"}

# Work Order Routes
@api_router.post("/work-orders", response_model=WorkOrder)
async def create_work_order(wo_data: WorkOrderCreate, current_user: User = Depends(get_current_user)):
    wo_dict = wo_data.dict()
    wo_dict["created_by"] = current_user.id
    
    # Handle unassigned technician
    if wo_dict.get("technician_id") == "unassigned":
        wo_dict["technician_id"] = None
    
    work_order = WorkOrder(**wo_dict)
    
    await db.work_orders.insert_one(work_order.dict())
    return work_order

@api_router.get("/work-orders", response_model=List[WorkOrder])
async def get_work_orders(current_user: User = Depends(get_current_user)):
    query = {}
    if current_user.role == UserRole.TECHNICIAN:
        query["technician_id"] = current_user.id
    
    work_orders = await db.work_orders.find(query).to_list(1000)
    return [WorkOrder(**wo) for wo in work_orders]

@api_router.put("/work-orders/{work_order_id}", response_model=WorkOrder)
async def update_work_order(
    work_order_id: str, 
    update_data: WorkOrderUpdate,
    current_user: User = Depends(get_current_user)
):
    work_order = await db.work_orders.find_one({"id": work_order_id})
    if not work_order:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Check permissions
    if current_user.role == UserRole.TECHNICIAN:
        if work_order.get("technician_id") != current_user.id:
            raise HTTPException(status_code=403, detail="Can only update your own work orders")
    elif current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    # Get old status for notification comparison
    old_status = work_order.get("status")
    
    update_dict = {k: v for k, v in update_data.dict().items() if v is not None}
    
    if update_dict:
        await db.work_orders.update_one({"id": work_order_id}, {"$set": update_dict})
        work_order.update(update_dict)
    
    # Get updated work order
    updated_work_order = await db.work_orders.find_one({"id": work_order_id})
    new_status = updated_work_order.get("status")
    
    # Handle inventory when work order status changes to completed
    if old_status != new_status and new_status == "completed":
        try:
            # Deduct spare parts stock
            required_parts = updated_work_order.get("required_parts", [])
            parts_consumed = []
            for part_item in required_parts:
                part_id = part_item.get("part_id")
                quantity = part_item.get("quantity", 0)
                if part_id and quantity > 0:
                    # Update spare part stock
                    spare_part = await db.spare_parts.find_one({"id": part_id})
                    if spare_part:
                        new_stock = spare_part.get("current_stock", 0) - quantity
                        if new_stock >= 0:
                            await db.spare_parts.update_one(
                                {"id": part_id},
                                {"$set": {
                                    "current_stock": new_stock,
                                    "updated_at": datetime.now(timezone.utc).isoformat()
                                }}
                            )
                            # Log stock movement
                            stock_movement = {
                                "id": str(uuid.uuid4()),
                                "part_id": part_id,
                                "part_name": spare_part.get("name"),
                                "movement_type": "work_order_consumption",
                                "quantity_change": -quantity,
                                "old_stock": spare_part.get("current_stock", 0),
                                "new_stock": new_stock,
                                "reason": f"Used in work order: {updated_work_order.get('title')}",
                                "work_order_id": work_order_id,
                                "user_id": current_user.id,
                                "user_name": current_user.name,
                                "timestamp": datetime.now(timezone.utc).isoformat()
                            }
                            await db.stock_movements.insert_one(stock_movement)
                            parts_consumed.append({
                                "part_id": part_id,
                                "part_name": spare_part.get("name"),
                                "quantity": quantity,
                                "consumed_at": datetime.now(timezone.utc).isoformat()
                            })
                        else:
                            logger.warning(f"Insufficient stock for part {part_id}: needed {quantity}, available {spare_part.get('current_stock', 0)}")
            
            # Update work order with consumed parts
            if parts_consumed:
                await db.work_orders.update_one(
                    {"id": work_order_id},
                    {"$set": {"parts_consumed": parts_consumed}}
                )
            
            # Return tools to available status
            required_tools = updated_work_order.get("required_tools", [])
            for tool_id in required_tools:
                if tool_id:
                    await db.tools.update_one(
                        {"id": tool_id},
                        {"$set": {
                            "assigned_to": None,
                            "assigned_date": None,
                            "updated_at": datetime.now(timezone.utc).isoformat()
                        }}
                    )
            
            # Clear tools_assigned field
            if required_tools:
                await db.work_orders.update_one(
                    {"id": work_order_id},
                    {"$set": {"tools_assigned": []}}
                )
                
            logger.info(f"Work order {work_order_id} completed: consumed {len(parts_consumed)} parts, returned {len(required_tools)} tools")
            
        except Exception as e:
            logger.error(f"Error handling inventory for completed work order: {e}")
    
    # Handle tool assignment when work order starts (status = in_progress)
    if old_status != new_status and new_status == "in_progress":
        try:
            required_tools = updated_work_order.get("required_tools", [])
            technician_id = updated_work_order.get("technician_id")
            tools_assigned = []
            for tool_id in required_tools:
                if tool_id and technician_id:
                    # Assign tool to technician
                    await db.tools.update_one(
                        {"id": tool_id, "assigned_to": None},  # Only assign if not already assigned
                        {"$set": {
                            "assigned_to": technician_id,
                            "assigned_date": datetime.now(timezone.utc).isoformat(),
                            "updated_at": datetime.now(timezone.utc).isoformat()
                        }}
                    )
                    tools_assigned.append(tool_id)
            
            # Update work order with assigned tools
            if tools_assigned:
                await db.work_orders.update_one(
                    {"id": work_order_id},
                    {"$set": {"tools_assigned": tools_assigned}}
                )
                
            logger.info(f"Work order {work_order_id} started: assigned {len(tools_assigned)} tools to technician {technician_id}")
            
        except Exception as e:
            logger.error(f"Error assigning tools for work order: {e}")
    
    # Re-fetch the updated work order to get all changes
    updated_work_order = await db.work_orders.find_one({"id": work_order_id})
    
    # Send email notification if status changed
    if old_status != new_status and updated_work_order.get("technician_id"):
        try:
            # Get technician email
            technician = await db.users.find_one({"id": updated_work_order["technician_id"]})
            if technician and technician.get("email"):
                # Send notification in background
                asyncio.create_task(
                    email_service.send_work_order_notification(
                        technician["email"], 
                        updated_work_order, 
                        new_status
                    )
                )
        except Exception as e:
            logger.error(f"Failed to send work order notification: {e}")
    
    return WorkOrder(**updated_work_order)

# Preventive Maintenance Routes
@api_router.post("/preventive-schedules", response_model=PreventiveSchedule)
async def create_preventive_schedule(
    schedule_data: PreventiveScheduleCreate, 
    current_user: User = Depends(get_current_user)
):
    schedule_dict = schedule_data.dict()
    schedule_dict["created_by"] = current_user.id
    
    # Calculate next execution based on frequency and environmental factors
    from datetime import timedelta
    frequency_multipliers = {
        "weekly": 7,
        "monthly": 30, 
        "quarterly": 90,
        "yearly": 365
    }
    
    environment_factors = {
        "excellent": 1.5,
        "good": 1.2,
        "normal": 1.0,
        "poor": 0.8,
        "harsh": 0.6
    }
    
    base_days = frequency_multipliers.get(schedule_dict["frequency_type"], 30)
    env_factor = environment_factors.get(schedule_dict["environment_factor"], 1.0)
    adjusted_days = int((base_days * schedule_dict["frequency_value"]) * env_factor)
    
    next_execution = datetime.now(timezone.utc) + timedelta(days=adjusted_days)
    schedule_dict["next_execution"] = next_execution
    
    schedule = PreventiveSchedule(**schedule_dict)
    await db.preventive_schedules.insert_one(schedule.dict())
    return schedule

@api_router.get("/preventive-schedules", response_model=List[PreventiveSchedule])
async def get_preventive_schedules(current_user: User = Depends(get_current_user)):
    schedules = await db.preventive_schedules.find({"is_active": True}).to_list(1000)
    return [PreventiveSchedule(**schedule) for schedule in schedules]

@api_router.get("/preventive-schedules/{schedule_id}", response_model=PreventiveSchedule)
async def get_preventive_schedule(
    schedule_id: str, 
    current_user: User = Depends(get_current_user)
):
    schedule = await db.preventive_schedules.find_one({"id": schedule_id})
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return PreventiveSchedule(**schedule)

@api_router.put("/preventive-schedules/{schedule_id}", response_model=PreventiveSchedule)
async def update_preventive_schedule(
    schedule_id: str,
    schedule_data: PreventiveScheduleCreate,
    current_user: User = Depends(get_current_user)
):
    schedule = await db.preventive_schedules.find_one({"id": schedule_id})
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    
    update_dict = {k: v for k, v in schedule_data.dict().items() if v is not None}
    
    if update_dict:
        await db.preventive_schedules.update_one({"id": schedule_id}, {"$set": update_dict})
        schedule.update(update_dict)
    
    return PreventiveSchedule(**schedule)

@api_router.post("/preventive-schedules/{schedule_id}/execute")
async def execute_preventive_schedule(
    schedule_id: str,
    current_user: User = Depends(get_current_user)
):
    schedule = await db.preventive_schedules.find_one({"id": schedule_id})
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    
    # Create work order from schedule
    work_order_data = {
        "lift_id": schedule["lift_id"],
        "title": f"Preventive: {schedule['name']}",
        "description": schedule["description"],
        "maintenance_type": "preventive",
        "priority": "medium",
        "scheduled_date": datetime.now(timezone.utc),
        "estimated_duration": schedule.get("estimated_duration", 120),
        "created_by": current_user.id
    }
    
    work_order = WorkOrder(**work_order_data)
    await db.work_orders.insert_one(work_order.dict())
    
    # Update schedule's last execution and calculate next execution
    from datetime import timedelta
    frequency_multipliers = {"weekly": 7, "monthly": 30, "quarterly": 90, "yearly": 365}
    environment_factors = {"excellent": 1.5, "good": 1.2, "normal": 1.0, "poor": 0.8, "harsh": 0.6}
    
    base_days = frequency_multipliers.get(schedule["frequency_type"], 30)
    env_factor = environment_factors.get(schedule["environment_factor"], 1.0)
    adjusted_days = int((base_days * schedule["frequency_value"]) * env_factor)
    
    next_execution = datetime.now(timezone.utc) + timedelta(days=adjusted_days)
    
    await db.preventive_schedules.update_one(
        {"id": schedule_id}, 
        {
            "$set": {
                "last_execution": datetime.now(timezone.utc),
                "next_execution": next_execution
            }
        }
    )
    
    return {"message": "Preventive maintenance work order created successfully", "work_order_id": work_order.id}

@api_router.delete("/preventive-schedules/{schedule_id}")
async def delete_preventive_schedule(
    schedule_id: str, 
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
        
    schedule = await db.preventive_schedules.find_one({"id": schedule_id})
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    
    await db.preventive_schedules.delete_one({"id": schedule_id})
    return {"message": "Schedule deleted successfully"}

@api_router.post("/preventive-schedules/generate-work-orders")
async def generate_work_orders_manual(current_user: User = Depends(get_current_user)):
    """Manually trigger work order generation from preventive schedules"""
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    generated_count = await auto_generate_work_orders()
    return {
        "message": f"Generated {generated_count} work orders from preventive maintenance schedules",
        "generated_count": generated_count
    }

# Maintenance History Routes
@api_router.post("/maintenance-history", response_model=MaintenanceHistory)
async def create_maintenance_history(
    history_data: dict,
    current_user: User = Depends(get_current_user)
):
    history = MaintenanceHistory(**history_data)
    await db.maintenance_history.insert_one(history.dict())
    return history

@api_router.get("/maintenance-history/lift/{lift_id}", response_model=List[MaintenanceHistory])
async def get_lift_maintenance_history(
    lift_id: str,
    current_user: User = Depends(get_current_user)
):
    history = await db.maintenance_history.find({"lift_id": lift_id}).sort("date", -1).to_list(1000)
    return [MaintenanceHistory(**h) for h in history]

# File Upload Routes
@api_router.post("/upload/photo")
async def upload_photo(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user)
):
    try:
        content = await file.read()
        
        # Validate file type
        allowed_types = ['image/jpeg', 'image/jpg', 'image/png', 'image/gif', 'image/webp']
        if file.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail="Invalid file type")
        
        # Validate file size (max 10MB)
        if len(content) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File too large")
        
        # Generate unique filename
        file_extension = file.filename.split('.')[-1] if '.' in file.filename else 'jpg'
        unique_filename = f"{uuid.uuid4()}.{file_extension}"
        file_path = UPLOAD_DIR / unique_filename
        
        # Save file to disk
        async with aiofiles.open(file_path, 'wb') as f:
            await f.write(content)
        
        # Generate URL path for the file
        photo_url = f"/api/uploads/photos/{unique_filename}"
        
        # Save photo record to database
        photo_record = {
            "id": str(uuid.uuid4()),
            "filename": file.filename,
            "stored_filename": unique_filename,
            "content_type": file.content_type,
            "size": len(content),
            "url": photo_url,
            "file_path": str(file_path),
            "uploaded_by": current_user.id,
            "uploaded_at": datetime.now(timezone.utc).isoformat()
        }
        
        await db.photos.insert_one(photo_record)
        
        return {
            "id": photo_record["id"],
            "url": photo_url,
            "filename": file.filename
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Photo upload error: {str(e)}")
        raise HTTPException(status_code=500, detail="Upload failed")

@api_router.delete("/upload/photo/{photo_id}")
async def delete_photo(
    photo_id: str,
    current_user: User = Depends(get_current_user)
):
    # Find photo record
    photo = await db.photos.find_one({"id": photo_id})
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")
    
    # Delete file from disk
    try:
        file_path = photo.get("file_path")
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
    except Exception as e:
        logger.warning(f"Could not delete photo file: {e}")
    
    # Delete from database
    result = await db.photos.delete_one({"id": photo_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Photo not found")
    
    return {"message": "Photo deleted successfully"}
    
# Notification Routes
@api_router.get("/notifications", response_model=List[Notification])
async def get_notifications(current_user: User = Depends(get_current_user)):
    notifications = await db.notifications.find({"user_id": current_user.id}).sort("created_at", -1).to_list(50)
    return [Notification(**notification) for notification in notifications]

@api_router.post("/notifications", response_model=Notification)
async def create_notification(
    notification_data: NotificationCreate,
    current_user: User = Depends(get_current_user)
):
    notification = Notification(**notification_data.dict())
    await db.notifications.insert_one(notification.dict())
    return notification

@api_router.put("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user)
):
    result = await db.notifications.update_one(
        {"id": notification_id, "user_id": current_user.id},
        {"$set": {"read": True}}
    )
    
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Notification not found")
    
    return {"message": "Notification marked as read"}

@api_router.put("/notifications/mark-all-read")
async def mark_all_notifications_read(current_user: User = Depends(get_current_user)):
    result = await db.notifications.update_many(
        {"user_id": current_user.id, "read": False},
        {"$set": {"read": True}}
    )
    
    return {"message": f"{result.modified_count} notifications marked as read"}

@api_router.delete("/notifications/{notification_id}")
async def delete_notification(
    notification_id: str,
    current_user: User = Depends(get_current_user)
):
    result = await db.notifications.delete_one(
        {"id": notification_id, "user_id": current_user.id}
    )
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Notification not found")
    
    return {"message": "Notification deleted"}

# KPI and Analytics Routes
@api_router.get("/analytics/technician-kpi", response_model=List[KPIMetrics])
async def get_technician_kpi(current_user: User = Depends(get_current_user)):
    # Fetch all technicians and all work orders in parallel to avoid N+1 queries
    technicians = await db.users.find({"role": "technician"}).to_list(1000)
    all_work_orders = await db.work_orders.find({"technician_id": {"$exists": True, "$ne": None}}).to_list(10000)
    
    # Group work orders by technician_id for O(1) lookup
    work_orders_by_tech = {}
    for wo in all_work_orders:
        tech_id = wo.get("technician_id")
        if tech_id:
            if tech_id not in work_orders_by_tech:
                work_orders_by_tech[tech_id] = []
            work_orders_by_tech[tech_id].append(wo)
    
    kpi_metrics = []
    
    for tech in technicians:
        # Get work orders for this technician from pre-fetched data
        work_orders = work_orders_by_tech.get(tech["id"], [])
        completed_work_orders = [wo for wo in work_orders if wo["status"] == "completed"]
        
        # Calculate metrics
        total_work_orders = len(work_orders)
        completed_count = len(completed_work_orders)
        
        # Calculate average response time (time between created and started)
        response_times = []
        for wo in work_orders:
            if wo.get("started_at") and wo.get("created_at"):
                start_time = wo["started_at"] if isinstance(wo["started_at"], datetime) else datetime.fromisoformat(wo["started_at"].replace('Z', '+00:00'))
                created_time = wo["created_at"] if isinstance(wo["created_at"], datetime) else datetime.fromisoformat(wo["created_at"].replace('Z', '+00:00'))
                response_time = (start_time - created_time).total_seconds() / 3600  # hours
                response_times.append(response_time)
        
        avg_response_time = sum(response_times) / len(response_times) if response_times else 0
        
        # Calculate average completion time (time between started and completed)
        completion_times = []
        for wo in completed_work_orders:
            if wo.get("completed_at") and wo.get("started_at"):
                completed_time = wo["completed_at"] if isinstance(wo["completed_at"], datetime) else datetime.fromisoformat(wo["completed_at"].replace('Z', '+00:00'))
                started_time = wo["started_at"] if isinstance(wo["started_at"], datetime) else datetime.fromisoformat(wo["started_at"].replace('Z', '+00:00'))
                completion_time = (completed_time - started_time).total_seconds() / 3600  # hours
                completion_times.append(completion_time)
        
        avg_completion_time = sum(completion_times) / len(completion_times) if completion_times else 0
        
        # Calculate completion rate
        completion_rate = (completed_count / total_work_orders * 100) if total_work_orders > 0 else 0
        
        # Current workload (pending + in_progress)
        current_workload = len([wo for wo in work_orders if wo["status"] in ["pending", "in_progress"]])
        
        # Last activity
        last_activity = None
        if work_orders:
            latest_wo = max(work_orders, key=lambda x: x.get("created_at", datetime.min))
            last_activity = latest_wo.get("created_at")
            if isinstance(last_activity, str):
                last_activity = datetime.fromisoformat(last_activity.replace('Z', '+00:00'))
        
        kpi_metrics.append(KPIMetrics(
            technician_id=tech["id"],
            technician_name=tech["name"],
            total_work_orders=total_work_orders,
            completed_work_orders=completed_count,
            avg_response_time=round(avg_response_time, 2),
            avg_completion_time=round(avg_completion_time, 2),
            completion_rate=round(completion_rate, 2),
            current_workload=current_workload,
            last_activity=last_activity
        ))
    
    return kpi_metrics

@api_router.get("/analytics/lift-maintenance-history", response_model=List[LiftMaintenanceHistory])
async def get_lift_maintenance_analytics(current_user: User = Depends(get_current_user)):
    lifts = await db.lifts.find().to_list(1000)
    maintenance_analytics = []
    
    for lift in lifts:
        # Get maintenance history for this lift
        work_orders = await db.work_orders.find({"lift_id": lift["id"], "status": "completed"}).to_list(1000)
        
        total_maintenance = len(work_orders)
        
        # Calculate maintenance intervals
        intervals = []
        if len(work_orders) > 1:
            sorted_work_orders = sorted(work_orders, key=lambda x: x.get("completed_at", datetime.min))
            for i in range(1, len(sorted_work_orders)):
                prev_date = sorted_work_orders[i-1].get("completed_at")
                curr_date = sorted_work_orders[i].get("completed_at")
                if prev_date and curr_date:
                    if isinstance(prev_date, str):
                        prev_date = datetime.fromisoformat(prev_date.replace('Z', '+00:00'))
                    if isinstance(curr_date, str):
                        curr_date = datetime.fromisoformat(curr_date.replace('Z', '+00:00'))
                    interval = (curr_date - prev_date).days
                    intervals.append(interval)
        
        avg_maintenance_interval = sum(intervals) / len(intervals) if intervals else 30
        
        # Calculate total downtime (estimated)
        durations = []
        for wo in work_orders:
            duration = wo.get("actual_duration") or wo.get("estimated_duration") or 120
            if duration is not None:
                durations.append(duration)
        total_downtime = sum(durations) / 60 if durations else 0  # hours
        
        # Estimate maintenance cost (placeholder calculation)
        maintenance_cost = total_maintenance * 1500000  # IDR 1.5M per maintenance
        
        # Calculate reliability score based on maintenance frequency and issues
        target_interval = 90  # target 90 days between maintenance
        reliability_score = min(100, (avg_maintenance_interval / target_interval) * 100) if avg_maintenance_interval > 0 else 90
        
        maintenance_analytics.append(LiftMaintenanceHistory(
            lift_id=lift["id"],
            lift_name=lift["name"],
            total_maintenance=total_maintenance,
            last_maintenance=lift.get("last_maintenance"),
            next_maintenance=lift.get("next_maintenance"),
            avg_maintenance_interval=round(avg_maintenance_interval, 1),
            total_downtime=round(total_downtime, 2),
            maintenance_cost=maintenance_cost,
            reliability_score=round(reliability_score, 2)
        ))
    
    return maintenance_analytics

# Notification Helper Functions
async def create_system_notification(user_id: str, notification_type: str, title: str, message: str, related_id: str = None, related_type: str = None):
    """Helper function to create system notifications"""
    notification = Notification(
        user_id=user_id,
        type=notification_type,
        title=title,
        message=message,
        related_id=related_id,
        related_type=related_type
    )
    await db.notifications.insert_one(notification.dict())
    return notification

async def notify_maintenance_reminder(lift_id: str, days_until_maintenance: int):
    """Send maintenance reminder notifications"""
    lift = await db.lifts.find_one({"id": lift_id})
    if not lift:
        return
    
    # Notify all technicians and admins
    users = await db.users.find({"role": {"$in": ["admin", "technician"]}}).to_list(1000)
    
    for user in users:
        await create_system_notification(
            user_id=user["id"],
            notification_type="reminder",
            title="Maintenance Reminder",
            message=f"Lift {lift['name']} memerlukan maintenance dalam {days_until_maintenance} hari",
            related_id=lift_id,
            related_type="lift"
        )

async def notify_work_order_completion(work_order_id: str):
    """Send work order completion notifications"""
    work_order = await db.work_orders.find_one({"id": work_order_id})
    if not work_order:
        return
    
    lift = await db.lifts.find_one({"id": work_order["lift_id"]})
    technician = await db.users.find_one({"id": work_order.get("technician_id")})
    
    # Notify admins
    admins = await db.users.find({"role": "admin"}).to_list(1000)
    
    for admin in admins:
        await create_system_notification(
            user_id=admin["id"],
            notification_type="success",
            title="Work Order Completed",
            message=f"Work order '{work_order['title']}' untuk {lift['name'] if lift else 'Unknown Lift'} telah diselesaikan oleh {technician['name'] if technician else 'Unknown Technician'}",
            related_id=work_order_id,
            related_type="work_order"
        )

# User Routes
@api_router.get("/users", response_model=List[User])
async def get_users(current_user: User = Depends(get_current_user)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied")
    
    users = await db.users.find().to_list(1000)
    return [User(**user) for user in users]

# AI Assistant Routes
@api_router.post("/ai/chat", response_model=AIResponse)
async def ai_chat(message: AIMessage, current_user: User = Depends(get_current_user)):
    try:
        # Get current system data for context
        lifts_count = await db.lifts.count_documents({})
        work_orders_count = await db.work_orders.count_documents({})
        pending_work_orders = await db.work_orders.count_documents({"status": "pending"})
        
        # Get recent work orders for analysis
        recent_work_orders = await db.work_orders.find().sort("created_at", -1).limit(10).to_list(10)
        
        # Build context
        context = f"""
        Sistem CMMS Lift - Data Terkini:
        - Total Lift: {lifts_count}
        - Total Work Order: {work_orders_count}
        - Work Order Pending: {pending_work_orders}
        
        Work Order Terbaru:
        """
        
        for wo in recent_work_orders[:5]:
            context += f"- {wo.get('title', 'N/A')}: {wo.get('status', 'N/A')} (Priority: {wo.get('priority', 'N/A')})\n"
        
        # Initialize AI chat
        system_message = f"""
        Anda adalah AI Assistant untuk sistem CMMS (Computerized Maintenance Management System) khusus lift.
        
        Tugas Anda:
        1. Menganalisis tren maintenance dan memberikan rekomendasi
        2. Membantu troubleshooting masalah lift
        3. Memberikan saran preventive maintenance
        4. Menjawab pertanyaan teknis seputar maintenance lift
        
        Data sistem saat ini:
        {context}
        
        Jawab dalam bahasa Indonesia dengan profesional dan memberikan actionable insights.
        """
        
        chat = LlmChat(
            api_key=EMERGENT_LLM_KEY,
            session_id=f"user-{current_user.id}",
            system_message=system_message
        ).with_model("openai", "gpt-4o-mini")
        
        user_message = UserMessage(text=message.message)
        response = await chat.send_message(user_message)
        
        return AIResponse(response=response, context="AI Assistant CMMS")
        
    except Exception as e:
        logger.error(f"AI Chat error: {str(e)}")
        raise HTTPException(status_code=500, detail="AI service temporarily unavailable")

# Email notification routes
@api_router.post("/notifications/test-email")
async def test_email_notification(current_user: User = Depends(get_current_user)):
    """Test email notification system"""
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    try:
        # Send test email to current user
        success = await email_service.send_email(
            current_user.email,
            "CMMS Test Email",
            "<h1>Test Email</h1><p>This is a test email from Pillar Elevator CMMS System.</p>",
            "html"
        )
        
        if success:
            return {"message": "Test email sent successfully", "recipient": current_user.email}
        else:
            # Handle gracefully without SendGrid API key
            return {
                "message": "Email service configured but no SendGrid API key - email functionality simulated", 
                "recipient": current_user.email,
                "status": "simulated"
            }
            
    except Exception as e:
        logger.error(f"Test email error: {e}")
        # Return graceful response instead of 500 error
        return {
            "message": "Email service error handled gracefully - functionality simulated", 
            "recipient": current_user.email,
            "status": "error_handled",
            "error": str(e)
        }

@api_router.post("/notifications/daily-report")
async def send_daily_report_manual(current_user: User = Depends(get_current_user)):
    """Manually send daily report to all admins"""
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    try:
        # Get admin emails
        admins = await db.users.find({"role": "admin"}).to_list(1000)
        admin_emails = [admin["email"] for admin in admins if admin.get("email")]
        
        if not admin_emails:
            raise HTTPException(status_code=400, detail="No admin emails found")
        
        # Get report data
        total_lifts = await db.lifts.count_documents({})
        active_work_orders = await db.work_orders.count_documents({"status": {"$in": ["pending", "in_progress"]}})
        
        # Get completed today
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        completed_today = await db.work_orders.count_documents({
            "status": "completed",
            "completed_at": {"$gte": today.isoformat()}
        })
        
        # Get overdue work orders
        overdue_work_orders = await db.work_orders.count_documents({
            "status": {"$in": ["pending", "in_progress"]},
            "scheduled_date": {"$lt": datetime.now(timezone.utc).isoformat()}
        })
        
        # Get recent work orders
        recent_work_orders_raw = await db.work_orders.find({}).sort("created_at", -1).limit(5).to_list(5)
        
        # Convert to serializable format
        recent_work_orders = []
        for wo in recent_work_orders_raw:
            recent_work_orders.append({
                "title": wo.get("title", "N/A"),
                "status": wo.get("status", "N/A"),
                "priority": wo.get("priority", "medium"),
                "created_at": wo.get("created_at", "N/A")
            })
        
        report_data = {
            "total_lifts": total_lifts,
            "active_work_orders": active_work_orders,
            "completed_today": completed_today,
            "overdue_work_orders": overdue_work_orders,
            "recent_work_orders": recent_work_orders
        }
        
        # Send daily report
        success = await email_service.send_daily_report(admin_emails, report_data)
        
        if success:
            return {
                "message": "Daily report sent successfully", 
                "recipients": len(admin_emails),
                "report_data": report_data
            }
        else:
            # Handle gracefully without SendGrid API key
            return {
                "message": "Daily report generated but email service simulated (no SendGrid API key)", 
                "recipients": len(admin_emails),
                "report_data": report_data,
                "status": "simulated"
            }
            
    except Exception as e:
        logger.error(f"Daily report error: {e}")
        # Return graceful response instead of 500 error
        return {
            "message": "Daily report error handled gracefully - functionality simulated", 
            "recipients": len(admin_emails) if 'admin_emails' in locals() else 0,
            "status": "error_handled",
            "error": str(e)
        }

# Technician Session Model
class TechnicianSession(BaseModel):
    id: str
    technician_id: str
    technician_name: str
    check_in_time: str
    check_out_time: Optional[str] = None
    location: Optional[dict] = None
    device_info: Optional[dict] = None
    duration_minutes: Optional[int] = None

# Spare Parts Models
class SparePart(BaseModel):
    id: str
    name: str
    description: str
    part_number: str
    category: str  # electrical, mechanical, hydraulic, etc
    supplier_name: Optional[str] = None
    supplier_contact: Optional[str] = None
    unit_price: float
    currency: str = "IDR"
    current_stock: int
    minimum_stock: int
    maximum_stock: int
    unit: str  # pcs, meter, kg, etc
    location: str  # warehouse location
    condition: str = "new"  # new, used, refurbished
    created_at: str
    updated_at: str
    last_restock_date: Optional[str] = None
    notes: Optional[str] = None

class SparePartCreate(BaseModel):
    name: str
    description: str
    part_number: str
    category: str
    supplier_name: Optional[str] = None
    supplier_contact: Optional[str] = None
    unit_price: float
    currency: str = "IDR"
    current_stock: int
    minimum_stock: int
    maximum_stock: int
    unit: str
    location: str
    condition: str = "new"
    notes: Optional[str] = None

class SparePartUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    part_number: Optional[str] = None
    category: Optional[str] = None
    supplier_name: Optional[str] = None
    supplier_contact: Optional[str] = None
    unit_price: Optional[float] = None
    currency: Optional[str] = None
    current_stock: Optional[int] = None
    minimum_stock: Optional[int] = None
    maximum_stock: Optional[int] = None
    unit: Optional[str] = None
    location: Optional[str] = None
    condition: Optional[str] = None
    notes: Optional[str] = None

# Tools Models
class Tool(BaseModel):
    id: str
    name: str
    description: str
    tool_number: str
    category: str  # hand_tool, power_tool, measuring, safety
    brand: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    purchase_date: Optional[str] = None
    condition: str = "good"  # good, needs_repair, out_of_service
    location: str
    assigned_to: Optional[str] = None  # technician_id
    assigned_date: Optional[str] = None
    maintenance_schedule: Optional[str] = None  # monthly, quarterly, yearly
    last_maintenance: Optional[str] = None
    notes: Optional[str] = None
    created_at: str
    updated_at: str

class ToolCreate(BaseModel):
    name: str
    description: str
    tool_number: str
    category: str
    brand: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    purchase_date: Optional[str] = None
    condition: str = "good"
    location: str
    maintenance_schedule: Optional[str] = None
    notes: Optional[str] = None

class ToolUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    tool_number: Optional[str] = None
    category: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    purchase_date: Optional[str] = None
    condition: Optional[str] = None
    location: Optional[str] = None
    assigned_to: Optional[str] = None
    maintenance_schedule: Optional[str] = None
    last_maintenance: Optional[str] = None
    notes: Optional[str] = None

# Spare Parts Routes
@api_router.get("/spare-parts", response_model=List[SparePart])
async def get_spare_parts(
    category: Optional[str] = None,
    low_stock: Optional[bool] = None,
    current_user: User = Depends(get_current_user)
):
    filter_query = {}
    
    if category:
        filter_query["category"] = category
    
    if low_stock:
        # Find parts where current_stock <= minimum_stock
        parts = await db.spare_parts.find(filter_query).to_list(1000)
        low_stock_parts = [part for part in parts if part.get("current_stock", 0) <= part.get("minimum_stock", 0)]
        return [SparePart(**part) for part in low_stock_parts]
    
    parts = await db.spare_parts.find(filter_query).to_list(1000)
    return [SparePart(**part) for part in parts]

@api_router.post("/spare-parts", response_model=SparePart)
async def create_spare_part(
    part_data: SparePartCreate,
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    # Check if part_number already exists
    existing_part = await db.spare_parts.find_one({"part_number": part_data.part_number})
    if existing_part:
        raise HTTPException(status_code=400, detail="Part number already exists")
    
    part_dict = {
        "id": str(uuid.uuid4()),
        **part_data.dict(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "last_restock_date": datetime.now(timezone.utc).isoformat()
    }
    
    await db.spare_parts.insert_one(part_dict)
    return SparePart(**part_dict)

@api_router.get("/spare-parts/{part_id}", response_model=SparePart)
async def get_spare_part(part_id: str, current_user: User = Depends(get_current_user)):
    part = await db.spare_parts.find_one({"id": part_id})
    if not part:
        raise HTTPException(status_code=404, detail="Spare part not found")
    return SparePart(**part)

@api_router.put("/spare-parts/{part_id}", response_model=SparePart)
async def update_spare_part(
    part_id: str,
    update_data: SparePartUpdate,
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    part = await db.spare_parts.find_one({"id": part_id})
    if not part:
        raise HTTPException(status_code=404, detail="Spare part not found")
    
    update_dict = {}
    for field, value in update_data.dict(exclude_unset=True).items():
        if value is not None:
            update_dict[field] = value
    
    if update_dict:
        update_dict["updated_at"] = datetime.now(timezone.utc).isoformat()
        
        # If stock is being updated, update restock date
        if "current_stock" in update_dict:
            update_dict["last_restock_date"] = datetime.now(timezone.utc).isoformat()
        
        await db.spare_parts.update_one({"id": part_id}, {"$set": update_dict})
    
    updated_part = await db.spare_parts.find_one({"id": part_id})
    return SparePart(**updated_part)

@api_router.delete("/spare-parts/{part_id}")
async def delete_spare_part(part_id: str, current_user: User = Depends(get_current_user)):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    part = await db.spare_parts.find_one({"id": part_id})
    if not part:
        raise HTTPException(status_code=404, detail="Spare part not found")
    
    await db.spare_parts.delete_one({"id": part_id})
    return {"message": "Spare part deleted successfully"}

@api_router.post("/spare-parts/{part_id}/adjust-stock")
async def adjust_spare_part_stock(
    part_id: str,
    adjustment: dict,
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN, UserRole.TECHNICIAN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    part = await db.spare_parts.find_one({"id": part_id})
    if not part:
        raise HTTPException(status_code=404, detail="Spare part not found")
    
    quantity_change = adjustment.get("quantity", 0)
    reason = adjustment.get("reason", "Manual adjustment")
    
    new_stock = part["current_stock"] + quantity_change
    
    if new_stock < 0:
        raise HTTPException(status_code=400, detail="Insufficient stock")
    
    # Log the stock movement
    stock_movement = {
        "id": str(uuid.uuid4()),
        "part_id": part_id,
        "part_name": part["name"],
        "movement_type": "adjustment",
        "quantity_change": quantity_change,
        "old_stock": part["current_stock"],
        "new_stock": new_stock,
        "reason": reason,
        "user_id": current_user.id,
        "user_name": current_user.name,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    
    await db.stock_movements.insert_one(stock_movement)
    
    # Update the part stock
    await db.spare_parts.update_one(
        {"id": part_id}, 
        {
            "$set": {
                "current_stock": new_stock,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "last_restock_date": datetime.now(timezone.utc).isoformat() if quantity_change > 0 else part.get("last_restock_date")
            }
        }
    )
    
    return {"message": "Stock adjusted successfully", "new_stock": new_stock}

# Tools Routes
@api_router.get("/tools", response_model=List[Tool])
async def get_tools(
    category: Optional[str] = None,
    condition: Optional[str] = None,
    available: Optional[bool] = None,
    assigned_to: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    filter_query = {}
    
    if category:
        filter_query["category"] = category
    
    if condition:
        filter_query["condition"] = condition
    
    if assigned_to:
        filter_query["assigned_to"] = assigned_to
    
    if available is not None:
        if available:
            filter_query["assigned_to"] = None
        else:
            filter_query["assigned_to"] = {"$ne": None}
    
    tools = await db.tools.find(filter_query).to_list(1000)
    return [Tool(**tool) for tool in tools]

@api_router.post("/tools", response_model=Tool)
async def create_tool(
    tool_data: ToolCreate,
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    # Check if tool_number already exists
    existing_tool = await db.tools.find_one({"tool_number": tool_data.tool_number})
    if existing_tool:
        raise HTTPException(status_code=400, detail="Tool number already exists")
    
    tool_dict = {
        "id": str(uuid.uuid4()),
        **tool_data.dict(),
        "assigned_to": None,
        "assigned_date": None,
        "last_maintenance": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    
    await db.tools.insert_one(tool_dict)
    return Tool(**tool_dict)

@api_router.get("/tools/{tool_id}", response_model=Tool)
async def get_tool(tool_id: str, current_user: User = Depends(get_current_user)):
    tool = await db.tools.find_one({"id": tool_id})
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    return Tool(**tool)

@api_router.put("/tools/{tool_id}", response_model=Tool)
async def update_tool(
    tool_id: str,
    update_data: ToolUpdate,
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    tool = await db.tools.find_one({"id": tool_id})
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    
    update_dict = {}
    for field, value in update_data.dict(exclude_unset=True).items():
        if value is not None:
            update_dict[field] = value
    
    if update_dict:
        update_dict["updated_at"] = datetime.now(timezone.utc).isoformat()
        
        # If assigning/unassigning tool, update assigned_date
        if "assigned_to" in update_dict:
            if update_dict["assigned_to"]:
                update_dict["assigned_date"] = datetime.now(timezone.utc).isoformat()
            else:
                update_dict["assigned_date"] = None
        
        await db.tools.update_one({"id": tool_id}, {"$set": update_dict})
    
    updated_tool = await db.tools.find_one({"id": tool_id})
    return Tool(**updated_tool)

@api_router.delete("/tools/{tool_id}")
async def delete_tool(tool_id: str, current_user: User = Depends(get_current_user)):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    tool = await db.tools.find_one({"id": tool_id})
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    
    if tool.get("assigned_to"):
        raise HTTPException(status_code=400, detail="Cannot delete tool that is currently assigned")
    
    await db.tools.delete_one({"id": tool_id})
    return {"message": "Tool deleted successfully"}

@api_router.post("/tools/{tool_id}/assign")
async def assign_tool(
    tool_id: str,
    assignment: dict,
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    tool = await db.tools.find_one({"id": tool_id})
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    
    if tool.get("assigned_to"):
        raise HTTPException(status_code=400, detail="Tool is already assigned")
    
    technician_id = assignment.get("technician_id")
    if not technician_id:
        raise HTTPException(status_code=400, detail="Technician ID is required")
    
    # Verify technician exists
    technician = await db.users.find_one({"id": technician_id, "role": "technician"})
    if not technician:
        raise HTTPException(status_code=404, detail="Technician not found")
    
    await db.tools.update_one(
        {"id": tool_id}, 
        {
            "$set": {
                "assigned_to": technician_id,
                "assigned_date": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat()
            }
        }
    )
    
    return {"message": f"Tool assigned to {technician['name']} successfully"}

@api_router.post("/tools/{tool_id}/unassign")
async def unassign_tool(
    tool_id: str,
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in [UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    tool = await db.tools.find_one({"id": tool_id})
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    
    if not tool.get("assigned_to"):
        raise HTTPException(status_code=400, detail="Tool is not currently assigned")
    
    await db.tools.update_one(
        {"id": tool_id}, 
        {
            "$set": {
                "assigned_to": None,
                "assigned_date": None,
                "updated_at": datetime.now(timezone.utc).isoformat()
            }
        }
    )
    
    return {"message": "Tool unassigned successfully"}

# Technician Check-In/Out Routes
@api_router.post("/technician/check-in", response_model=TechnicianSession)
async def check_in_technician(
    request: dict,
    current_user: User = Depends(get_current_user)
):
    if current_user.role != UserRole.TECHNICIAN:
        raise HTTPException(status_code=403, detail="Only technicians can check-in")
    
    # Check if already checked in
    existing_session = await db.technician_sessions.find_one({
        "technician_id": current_user.id,
        "check_out_time": None
    })
    
    if existing_session:
        raise HTTPException(status_code=400, detail="Already checked in")
    
    session_data = {
        "id": str(uuid.uuid4()),
        "technician_id": current_user.id,
        "technician_name": current_user.name,
        "check_in_time": datetime.now(timezone.utc).isoformat(),
        "location": request.get("location"),
        "device_info": request.get("device_info"),
        "check_out_time": None,
        "duration_minutes": None
    }
    
    await db.technician_sessions.insert_one(session_data)
    return TechnicianSession(**session_data)

@api_router.post("/technician/check-out")
async def check_out_technician(
    request: dict,
    current_user: User = Depends(get_current_user)
):
    if current_user.role != UserRole.TECHNICIAN:
        raise HTTPException(status_code=403, detail="Only technicians can check-out")
    
    # Find active session
    session = await db.technician_sessions.find_one({
        "technician_id": current_user.id,
        "check_out_time": None
    })
    
    if not session:
        raise HTTPException(status_code=400, detail="No active check-in session found")
    
    check_out_time = datetime.now(timezone.utc)
    check_in_time = datetime.fromisoformat(session["check_in_time"].replace('Z', '+00:00'))
    duration_minutes = int((check_out_time - check_in_time).total_seconds() / 60)
    
    await db.technician_sessions.update_one(
        {"id": session["id"]},
        {
            "$set": {
                "check_out_time": check_out_time.isoformat(),
                "duration_minutes": duration_minutes,
                "checkout_location": request.get("location")
            }
        }
    )
    
    return {"message": "Check-out successful", "duration_minutes": duration_minutes}

@api_router.get("/technician/current-session", response_model=TechnicianSession)
async def get_current_session(current_user: User = Depends(get_current_user)):
    if current_user.role != UserRole.TECHNICIAN:
        raise HTTPException(status_code=403, detail="Only technicians can access sessions")
    
    session = await db.technician_sessions.find_one({
        "technician_id": current_user.id,
        "check_out_time": None
    })
    
    if not session:
        raise HTTPException(status_code=404, detail="No active session")
    
    return TechnicianSession(**session)

@api_router.get("/technician/sessions", response_model=List[TechnicianSession])
async def get_technician_sessions(
    limit: int = 10,
    current_user: User = Depends(get_current_user)
):
    if current_user.role != UserRole.TECHNICIAN:
        raise HTTPException(status_code=403, detail="Only technicians can access sessions")
    
    sessions = await db.technician_sessions.find({
        "technician_id": current_user.id
    }).sort("check_in_time", -1).limit(limit).to_list(limit)
    
    return [TechnicianSession(**session) for session in sessions]

@api_router.get("/technicians", response_model=List[User])
async def get_technicians(current_user: User = Depends(get_current_user)):
    users = await db.users.find({"role": "technician"}).to_list(1000)
    return [User(**user) for user in users]

@api_router.get("/ai/recommendations", response_model=AIResponse)
async def get_ai_recommendations(current_user: User = Depends(get_current_user)):
    try:
        # Get comprehensive system data
        lifts = await db.lifts.find().to_list(1000)
        work_orders = await db.work_orders.find().sort("created_at", -1).limit(50).to_list(50)
        
        # Analyze patterns
        overdue_maintenance = []
        high_priority_pending = []
        frequent_issues = {}
        current_time = datetime.now(timezone.utc)
        
        for lift in lifts:
            if lift.get('next_maintenance'):
                next_maintenance = lift['next_maintenance']
                if isinstance(next_maintenance, str):
                    try:
                        next_maintenance = datetime.fromisoformat(next_maintenance.replace('Z', '+00:00'))
                    except:
                        continue
                elif isinstance(next_maintenance, datetime):
                    # Ensure timezone awareness
                    if next_maintenance.tzinfo is None:
                        next_maintenance = next_maintenance.replace(tzinfo=timezone.utc)
                else:
                    continue
                    
                if next_maintenance < current_time:
                    overdue_maintenance.append(lift['name'])
        
        for wo in work_orders:
            if wo.get('status') == 'pending' and wo.get('priority') in ['high', 'urgent']:
                high_priority_pending.append(wo)
            
            # Count issues by lift
            lift_id = wo.get('lift_id')
            if lift_id in frequent_issues:
                frequent_issues[lift_id] += 1
            else:
                frequent_issues[lift_id] = 1
        
        # Build analysis context
        analysis_context = f"""
        Analisis Sistem CMMS:
        
        Total Lift: {len(lifts)}
        Total Work Orders (50 terbaru): {len(work_orders)}
        
        Lift dengan Maintenance Terlambat: {len(overdue_maintenance)}
        {overdue_maintenance[:5] if overdue_maintenance else ['Tidak ada']}
        
        Work Order Prioritas Tinggi Pending: {len(high_priority_pending)}
        
        Lift dengan Issue Terbanyak:
        """
        
        # Find lifts with most issues
        frequent_issues_sorted = sorted(frequent_issues.items(), key=lambda x: x[1], reverse=True)[:3]
        for lift_id, count in frequent_issues_sorted:
            lift_name = next((lift['name'] for lift in lifts if lift['id'] == lift_id), 'Unknown')
            analysis_context += f"- {lift_name}: {count} issues\n"
        
        system_message = """
        Anda adalah AI Analyst untuk sistem CMMS lift. Berikan rekomendasi strategis berdasarkan data berikut:
        
        1. Identifikasi pola-pola yang memerlukan perhatian
        2. Berikan rekomendasi preventive maintenance
        3. Saran optimasi operasional
        4. Prioritas tindakan yang harus dilakukan
        
        Format jawaban:
        🔍 ANALISIS UTAMA:
        [analisis singkat]
        
        📋 REKOMENDASI:
        1. [rekomendasi prioritas tinggi]
        2. [rekomendasi preventif]
        3. [optimasi operasional]
        
        ⚠️ PERHATIAN SEGERA:
        [hal-hal yang perlu perhatian segera]
        
        Jawab dalam bahasa Indonesia, ringkas namun actionable.
        """
        
        chat = LlmChat(
            api_key=EMERGENT_LLM_KEY,
            session_id=f"recommendations-{current_user.id}",
            system_message=system_message
        ).with_model("openai", "gpt-4o-mini")
        
        user_message = UserMessage(text=analysis_context)
        response = await chat.send_message(user_message)
        
        return AIResponse(response=response, context="System Recommendations")
        
    except Exception as e:
        logger.error(f"AI Recommendations error: {str(e)}")
        raise HTTPException(status_code=500, detail="AI service temporarily unavailable")

# Include the router in the main app
app.include_router(api_router)

# Mount static files for photo uploads
app.mount("/api/uploads", StaticFiles(directory=str(UPLOAD_DIR.parent)), name="uploads")

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Background scheduler for preventive maintenance and daily reports
async def background_scheduler():
    """Background task that runs every hour to check for due preventive maintenance and daily reports"""
    while True:
        try:
            current_hour = datetime.now(timezone.utc).hour
            
            # Run preventive maintenance check every hour
            generated_count = await auto_generate_work_orders()
            if generated_count > 0:
                logger.info(f"Background scheduler generated {generated_count} work orders")
            
            # Send daily report at 8 AM UTC (can be adjusted)
            if current_hour == 8:
                try:
                    # Get admin emails
                    admins = await db.users.find({"role": "admin"}).to_list(1000)
                    admin_emails = [admin["email"] for admin in admins if admin.get("email")]
                    
                    if admin_emails:
                        # Get report data
                        total_lifts = await db.lifts.count_documents({})
                        active_work_orders = await db.work_orders.count_documents({"status": {"$in": ["pending", "in_progress"]}})
                        
                        # Get completed today
                        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
                        completed_today = await db.work_orders.count_documents({
                            "status": "completed",
                            "completed_at": {"$gte": today.isoformat()}
                        })
                        
                        # Get overdue work orders
                        overdue_work_orders = await db.work_orders.count_documents({
                            "status": {"$in": ["pending", "in_progress"]},
                            "scheduled_date": {"$lt": datetime.now(timezone.utc).isoformat()}
                        })
                        
                        # Get recent work orders
                        recent_work_orders_raw = await db.work_orders.find({}).sort("created_at", -1).limit(5).to_list(5)
                        
                        # Convert to serializable format
                        recent_work_orders = []
                        for wo in recent_work_orders_raw:
                            recent_work_orders.append({
                                "title": wo.get("title", "N/A"),
                                "status": wo.get("status", "N/A"),
                                "priority": wo.get("priority", "medium"),
                                "created_at": wo.get("created_at", "N/A")
                            })
                        
                        report_data = {
                            "total_lifts": total_lifts,
                            "active_work_orders": active_work_orders,
                            "completed_today": completed_today,
                            "overdue_work_orders": overdue_work_orders,
                            "recent_work_orders": recent_work_orders
                        }
                        
                        # Send daily report
                        success = await email_service.send_daily_report(admin_emails, report_data)
                        if success:
                            logger.info(f"Daily report sent to {len(admin_emails)} admins")
                        else:
                            logger.error("Failed to send daily report")
                            
                except Exception as e:
                    logger.error(f"Daily report background task error: {e}")
            
            await asyncio.sleep(3600)  # Run every hour
        except Exception as e:
            logger.error(f"Background scheduler error: {e}")
            await asyncio.sleep(300)  # Wait 5 minutes before retry

@app.on_event("startup")
async def startup_background_tasks():
    """Start background tasks when the application starts"""
    import asyncio
    
    # Start the background scheduler
    asyncio.create_task(background_scheduler())
    logger.info("Background preventive maintenance scheduler started")

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
