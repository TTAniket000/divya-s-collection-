# Template to add your remaining 200 sarees
# Copy-paste this into database.py's sample_sarees list

# Format each saree as a tuple inside the list:
# ("SKU", "Title", "Description", MRP, Price, Discount%, Fabric, Length, Blouse, Color, Variants, Work, Occasion, Wash, Stock, Tags, now, [("Photo Label", "Image URL"), ...])

# Example (replace with your actual data):
from datetime import datetime
import json
(

    "DC-106",
    "Example Saree Name",
    "Brief description of the weave, border, and feel.",
    4999,  # MRP
    3499,  # Selling Price
    30,    # Discount %
    "Silk",
    "5.5m Saree + 0.8m Blouse",
    "Included (Unstitched matching blouse)",
    "Emerald Green",
    json.dumps(["Emerald Green", "Gold", "Cream"]),
    "Zari",
    "Wedding",
    "Dry Clean Only",
    5,
    "New Arrival,Bestseller",
    datetime.now().strftime("%Y-%m-%d"),
    [
        ("Front View", "https://lh3.googleusercontent.com/..."),
        ("Pallu & Border", "https://lh3.googleusercontent.com/..."),
        ("Close-up", "https://lh3.googleusercontent.com/..."),
    ]
),

# ... repeat the above block for each of your 200 sarees
