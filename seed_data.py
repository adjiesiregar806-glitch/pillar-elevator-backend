"""
Seed Data Script for CMMS Pillar Elevator
Run this script after deploying to create initial demo data

Usage:
  python seed_data.py

Make sure to set MONGO_URL and DB_NAME environment variables first.
"""

import asyncio
import os
from motor.motor_asyncio import AsyncIOMotorClient
from passlib.context import CryptContext
from datetime import datetime, timezone, timedelta
import uuid

# Load environment
from dotenv import load_dotenv
load_dotenv()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

async def seed_database():
    # Connect to MongoDB
    mongo_url = os.environ.get('MONGO_URL')
    db_name = os.environ.get('DB_NAME', 'pillar_elevator')
    
    if not mongo_url:
        print("❌ Error: MONGO_URL environment variable not set!")
        return
    
    print(f"🔌 Connecting to MongoDB...")
    client = AsyncIOMotorClient(mongo_url)
    db = client[db_name]
    
    print(f"📦 Database: {db_name}")
    
    # Check if data already exists
    existing_users = await db.users.count_documents({})
    if existing_users > 0:
        print(f"⚠️  Database already has {existing_users} users. Skipping seed to avoid duplicates.")
        response = input("Do you want to clear and reseed? (yes/no): ")
        if response.lower() != 'yes':
            print("Aborted.")
            return
        # Clear existing data
        await db.users.delete_many({})
        await db.lifts.delete_many({})
        await db.work_orders.delete_many({})
        await db.spare_parts.delete_many({})
        await db.tools.delete_many({})
        await db.preventive_schedules.delete_many({})
        print("🗑️  Cleared existing data.")
    
    # ============ USERS ============
    print("\n👥 Creating users...")
    users = [
        {
            "id": str(uuid.uuid4()),
            "email": "admin@pillar-elevator.com",
            "name": "Admin Pillar",
            "hashed_password": pwd_context.hash("admin123"),
            "role": "admin",
            "phone": "+62812345678",
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "email": "tech@pillar-elevator.com",
            "name": "Budi Teknisi",
            "hashed_password": pwd_context.hash("tech123"),
            "role": "technician",
            "phone": "+62812345679",
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "email": "tech2@pillar-elevator.com",
            "name": "Andi Mekanik",
            "hashed_password": pwd_context.hash("tech123"),
            "role": "technician",
            "phone": "+62812345680",
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "email": "customer@pillar-elevator.com",
            "name": "PT Customer Indonesia",
            "hashed_password": pwd_context.hash("customer123"),
            "role": "customer",
            "phone": "+62812345681",
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    await db.users.insert_many(users)
    print(f"   ✅ Created {len(users)} users")
    
    # Get technician IDs for work orders
    tech_id = users[1]["id"]
    tech2_id = users[2]["id"]
    
    # ============ LIFTS ============
    print("\n🛗 Creating lifts...")
    lifts = [
        {
            "id": str(uuid.uuid4()),
            "name": "Lift A - Lobby Utama",
            "location": "Gedung Utama Lt. 1",
            "building": "Plaza Indonesia",
            "floor_range": "B2 - 25",
            "capacity": 1600,
            "brand": "Mitsubishi",
            "model": "NEXIEZ-MRL",
            "serial_number": "MIT-2024-001",
            "installation_date": "2020-01-15",
            "last_maintenance": datetime.now(timezone.utc).isoformat(),
            "status": "operational",
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Lift B - Service",
            "location": "Gedung Utama Lt. 1 Belakang",
            "building": "Plaza Indonesia",
            "floor_range": "B2 - 25",
            "capacity": 2000,
            "brand": "Schindler",
            "model": "3300",
            "serial_number": "SCH-2024-002",
            "installation_date": "2019-06-20",
            "last_maintenance": datetime.now(timezone.utc).isoformat(),
            "status": "operational",
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Lift C - Parkir",
            "location": "Area Parkir B1",
            "building": "Plaza Indonesia",
            "floor_range": "B3 - 5",
            "capacity": 1000,
            "brand": "Otis",
            "model": "Gen2",
            "serial_number": "OTS-2024-003",
            "installation_date": "2021-03-10",
            "last_maintenance": (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),
            "status": "maintenance",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    await db.lifts.insert_many(lifts)
    print(f"   ✅ Created {len(lifts)} lifts")
    
    lift_ids = [lift["id"] for lift in lifts]
    
    # ============ WORK ORDERS ============
    print("\n📋 Creating work orders...")
    work_orders = [
        {
            "id": str(uuid.uuid4()),
            "lift_id": lift_ids[0],
            "technician_id": tech_id,
            "title": "Maintenance Rutin - Lift A",
            "description": "Pemeriksaan rutin bulanan",
            "maintenance_type": "preventive",
            "priority": "medium",
            "status": "completed",
            "scheduled_date": (datetime.now(timezone.utc) - timedelta(days=5)).isoformat(),
            "completed_at": (datetime.now(timezone.utc) - timedelta(days=4)).isoformat(),
            "created_at": (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(),
            "photos_before": [],
            "photos_after": [],
            "required_parts": [],
            "required_tools": []
        },
        {
            "id": str(uuid.uuid4()),
            "lift_id": lift_ids[1],
            "technician_id": tech_id,
            "title": "Perbaikan Sensor Pintu - Lift B",
            "description": "Sensor pintu tidak berfungsi dengan baik",
            "maintenance_type": "corrective",
            "priority": "high",
            "status": "in_progress",
            "scheduled_date": datetime.now(timezone.utc).isoformat(),
            "created_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "photos_before": [],
            "photos_after": [],
            "required_parts": [],
            "required_tools": []
        },
        {
            "id": str(uuid.uuid4()),
            "lift_id": lift_ids[2],
            "technician_id": tech2_id,
            "title": "Inspeksi Tahunan - Lift C",
            "description": "Inspeksi keselamatan tahunan",
            "maintenance_type": "inspection",
            "priority": "medium",
            "status": "pending",
            "scheduled_date": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "photos_before": [],
            "photos_after": [],
            "required_parts": [],
            "required_tools": []
        }
    ]
    await db.work_orders.insert_many(work_orders)
    print(f"   ✅ Created {len(work_orders)} work orders")
    
    # ============ SPARE PARTS ============
    print("\n🔧 Creating spare parts...")
    spare_parts = [
        {
            "id": str(uuid.uuid4()),
            "name": "Brake Pads Set",
            "part_number": "BP-MIT-001",
            "category": "Brake System",
            "current_stock": 25,
            "minimum_stock": 5,
            "unit": "set",
            "price": 500000,
            "supplier": "Mitsubishi Parts Indonesia",
            "location": "Gudang A-01",
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Door Sensor",
            "part_number": "DS-UNV-002",
            "category": "Safety System",
            "current_stock": 15,
            "minimum_stock": 3,
            "unit": "pcs",
            "price": 350000,
            "supplier": "Elevator Parts Co.",
            "location": "Gudang A-02",
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Control Cable 25m",
            "part_number": "CC-25M-003",
            "category": "Electrical",
            "current_stock": 8,
            "minimum_stock": 2,
            "unit": "roll",
            "price": 1200000,
            "supplier": "Cable Solutions",
            "location": "Gudang B-01",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    await db.spare_parts.insert_many(spare_parts)
    print(f"   ✅ Created {len(spare_parts)} spare parts")
    
    # ============ TOOLS ============
    print("\n🔨 Creating tools...")
    tools = [
        {
            "id": str(uuid.uuid4()),
            "name": "Digital Multimeter",
            "tool_number": "TL-DMM-001",
            "category": "Electrical",
            "condition": "good",
            "assigned_to": None,
            "location": "Tool Room",
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Torque Wrench Set",
            "tool_number": "TL-TWR-002",
            "category": "Mechanical",
            "condition": "good",
            "assigned_to": None,
            "location": "Tool Room",
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Safety Harness",
            "tool_number": "TL-SFH-003",
            "category": "Safety",
            "condition": "good",
            "assigned_to": None,
            "location": "Safety Locker",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    await db.tools.insert_many(tools)
    print(f"   ✅ Created {len(tools)} tools")
    
    # ============ PREVENTIVE SCHEDULES ============
    print("\n📅 Creating preventive maintenance schedules...")
    schedules = [
        {
            "id": str(uuid.uuid4()),
            "lift_id": lift_ids[0],
            "task_description": "Pemeriksaan Rutin Bulanan",
            "frequency_unit": "month",
            "frequency_value": 1,
            "environmental_conditions": {
                "dust_level": "low",
                "moisture_level": "low"
            },
            "next_execution": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "lift_id": lift_ids[1],
            "task_description": "Inspeksi Keselamatan Tahunan",
            "frequency_unit": "year",
            "frequency_value": 1,
            "environmental_conditions": {
                "dust_level": "medium",
                "moisture_level": "low"
            },
            "next_execution": (datetime.now(timezone.utc) + timedelta(days=365)).isoformat(),
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    await db.preventive_schedules.insert_many(schedules)
    print(f"   ✅ Created {len(schedules)} preventive schedules")
    
    print("\n" + "="*50)
    print("🎉 Database seeding completed successfully!")
    print("="*50)
    print("\n📧 Login Credentials:")
    print("   Admin: admin@pillar-elevator.com / admin123")
    print("   Tech:  tech@pillar-elevator.com / tech123")
    print("   Tech2: tech2@pillar-elevator.com / tech123")
    print("   Customer: customer@pillar-elevator.com / customer123")
    print()
    
    client.close()

if __name__ == "__main__":
    asyncio.run(seed_database())
