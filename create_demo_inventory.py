import asyncio
import sys
import os

# Add the backend directory to the Python path
sys.path.append('/app/backend')

from motor.motor_asyncio import AsyncIOMotorClient
import uuid
from datetime import datetime, timezone

# MongoDB connection
MONGO_URL = "mongodb://localhost:27017"
DB_NAME = "test_database"

async def create_demo_inventory():
    # Connect to MongoDB
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]
    
    print("Creating demo inventory data...")
    
    # Demo Spare Parts
    spare_parts = [
        {
            "id": str(uuid.uuid4()),
            "name": "Brake Pads Set",
            "description": "High quality brake pads for elevator cabin",
            "part_number": "BP-001-ELV",
            "category": "safety",
            "supplier_name": "SafetyTech Supplies",
            "supplier_contact": "021-5555-1234",
            "unit_price": 750000.0,
            "currency": "IDR", 
            "current_stock": 25,
            "minimum_stock": 10,
            "maximum_stock": 50,
            "unit": "set",
            "location": "Warehouse A - Rack 12",
            "condition": "new",
            "notes": "Compatible with all elevator models",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "last_restock_date": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Control Cable 25m",
            "description": "Heavy duty control cable for elevator systems", 
            "part_number": "CC-025-HD",
            "category": "electrical",
            "supplier_name": "ElectroLink Corp",
            "supplier_contact": "021-5555-5678",
            "unit_price": 125000.0,
            "currency": "IDR",
            "current_stock": 8,
            "minimum_stock": 15,
            "maximum_stock": 40,
            "unit": "meter",
            "location": "Warehouse B - Section 3",
            "condition": "new", 
            "notes": "Fire resistant cable",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "last_restock_date": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Hydraulic Oil Filter",
            "description": "High efficiency oil filter for hydraulic systems",
            "part_number": "HOF-HD-001",
            "category": "hydraulic", 
            "supplier_name": "HydroMax Industries",
            "supplier_contact": "021-5555-9876",
            "unit_price": 285000.0,
            "currency": "IDR",
            "current_stock": 12,
            "minimum_stock": 8,
            "maximum_stock": 30,
            "unit": "pcs",
            "location": "Warehouse A - Section 5",
            "condition": "new",
            "notes": "Replace every 6 months",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "last_restock_date": datetime.now(timezone.utc).isoformat()
        }
    ]
    
    # Demo Tools
    tools = [
        {
            "id": str(uuid.uuid4()),
            "name": "Digital Multimeter Fluke 87V",
            "description": "Professional digital multimeter for electrical testing",
            "tool_number": "TL-001-FLUKE",
            "category": "electrical",
            "brand": "Fluke",
            "model": "87V",
            "serial_number": "FL87V-2024-001",
            "purchase_date": "2024-01-15T00:00:00Z",
            "condition": "good",
            "location": "Tool Storage Room A",
            "assigned_to": None,
            "assigned_date": None,
            "maintenance_schedule": "yearly",
            "last_maintenance": None,
            "notes": "High precision instrument for electrical troubleshooting",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Torque Wrench Set",
            "description": "Professional torque wrench set 10-150 Nm",
            "tool_number": "TL-002-TW150", 
            "category": "mechanical",
            "brand": "Gedore",
            "model": "TORCOFIX-K",
            "serial_number": "GED-TW-2024-002",
            "purchase_date": "2024-02-20T00:00:00Z",
            "condition": "good",
            "location": "Tool Storage Room B",
            "assigned_to": None,
            "assigned_date": None,
            "maintenance_schedule": "quarterly",
            "last_maintenance": None,
            "notes": "For precision bolt tightening in mechanical assemblies",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Safety Harness Premium",
            "description": "Full body safety harness for elevator shaft work", 
            "tool_number": "TL-003-SH-PREM",
            "category": "safety",
            "brand": "Miller",
            "model": "Titan-II",
            "serial_number": "MLR-TT2-2024-003",
            "purchase_date": "2024-03-10T00:00:00Z",
            "condition": "good",
            "location": "Safety Equipment Storage",
            "assigned_to": None,
            "assigned_date": None,
            "maintenance_schedule": "monthly",
            "last_maintenance": None,
            "notes": "Certified for elevator maintenance work",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    
    # Insert spare parts
    if spare_parts:
        await db.spare_parts.insert_many(spare_parts)
        print(f"✅ Inserted {len(spare_parts)} spare parts")
    
    # Insert tools
    if tools:
        await db.tools.insert_many(tools)
        print(f"✅ Inserted {len(tools)} tools")
    
    print("✅ Demo inventory data created successfully!")
    
    # Close connection
    client.close()

if __name__ == "__main__":
    asyncio.run(create_demo_inventory())