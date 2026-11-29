"""
ResuListic Database Connectivity & CRUD Verification Script
Tests Atlas handshake, reads collections/counts, performs an active
insert/read/delete cycle to ensure data persistence is functioning.
"""
import os
import sys
import socket
import datetime
import certifi
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError

load_dotenv()
uri = os.getenv("MONGODB_URI")

def run_db_healthcheck():
    print("=" * 65)
    print("       RESULISTIC DATABASE CONNECTIVITY & PERSISTENCE TEST")
    print("=" * 65)

    if not uri:
        print("[ERROR] MONGODB_URI not found in .env file.")
        return False

    # 1. TCP Route Check
    host = "ac-vdwafey-shard-00-00.qlfcuc9.mongodb.net"
    port = 27017
    print(f"\n[1/4] Checking TCP connection to Atlas ({host}:{port})...")
    try:
        sock = socket.create_connection((host, port), timeout=5)
        print("      -> TCP Route OK (Port 27017 reachable).")
        sock.close()
    except Exception as e:
        print(f"      -> TCP Route FAILED: {e}")
        return False

    # 2. PyMongo TLS Handshake
    print("\n[2/4] Authenticating & Handshaking via TLS (using certifi CAs)...")
    try:
        client = MongoClient(uri, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=5000)
        info = client.server_info()
        print(f"      -> SUCCESS! Connected to MongoDB Atlas v{info.get('version')}")
    except ServerSelectionTimeoutError as e:
        print("      -> CONNECTION REJECTED BY ATLAS FIREWALL / GATEWAY")
        print(f"         Error detail: {str(e)[:250]}...")
        print("\n[ROOT CAUSE]")
        print(" Atlas dropped the TLS handshake ([SSL: TLSV1_ALERT_INTERNAL_ERROR]).")
        print(" This happens because:")
        print("  1. Your current IP is NOT whitelisted in Atlas 'Network Access'.")
        print("     Fix: Add 0.0.0.0/0 (Allow from Anywhere) in cloud.mongodb.com")
        print("  2. Your Free M0 Cluster is currently 'PAUSED' in Atlas due to inactivity.")
        print("     Fix: Click 'Resume' in cloud.mongodb.com dashboard.")
        return False
    except Exception as e:
        print(f"      -> UNEXPECTED ERROR: {type(e).__name__}: {e}")
        return False

    # 3. Collection Inventory
    db = client.resulistic_db
    print("\n[3/4] Inspecting Collections and Stored Records...")
    try:
        collections = db.list_collection_names()
        print(f"      -> Found {len(collections)} active collections in 'resulistic_db':")
        for col_name in sorted(collections):
            count = db[col_name].count_documents({})
            print(f"         * {col_name:<25}: {count} documents")
    except Exception as e:
        print(f"      -> Failed reading collections: {e}")
        return False

    # 4. Active CRUD Persistence Test (Write -> Read -> Mutate -> Delete)
    print("\n[4/4] Testing Active Persistence (Create -> Read -> Delete)...")
    test_id = f"test_probe_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    test_doc = {
        "probe_id": test_id,
        "payload": "persistence_validation_probe",
        "created_at": datetime.datetime.now(datetime.timezone.utc),
        "status": "active"
    }

    try:
        # INSERT
        res = db._healthcheck_probe.insert_one(test_doc)
        print(f"      -> [CREATE] Inserted probe record: _id = {res.inserted_id}")

        # RETRIEVE
        retrieved = db._healthcheck_probe.find_one({"_id": res.inserted_id})
        if not retrieved or retrieved.get("probe_id") != test_id:
            print("      -> [READ] FAILED! Document not retrieved or data corrupted.")
            return False
        print(f"      -> [READ] Verified stored data integrity: probe_id = '{retrieved.get('probe_id')}'")

        # DELETE (Cleanup)
        del_res = db._healthcheck_probe.delete_one({"_id": res.inserted_id})
        print(f"      -> [DELETE] Cleaned probe document ({del_res.deleted_count} removed).")

        print("\n" + "=" * 65)
        print(" [VERDICT] DATABASE IS 100% OPERATIONAL & ACTIVELY STORING DATA!")
        print("=" * 65)
        return True
    except Exception as e:
        print(f"      -> CRUD Operations FAILED: {e}")
        return False

if __name__ == "__main__":
    success = run_db_healthcheck()
    sys.exit(0 if success else 1)
