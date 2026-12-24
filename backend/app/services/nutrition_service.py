"""
SUB ROSA Nutrition Intelligence Service.

Provides deterministic food search, portion conversion, nutrient calculation,
recipe breakdown, daily food logging, and patient allergy-aware safety checks.

Licensing & Data Provenance:
  - Standard single-ingredient foods use USDA FoodData Central public-domain reference values
    (optional live USDA API lookup supported when USDA_FDC_API_KEY is configured).
  - Household Indian kitchen portion conventions & Dal Tadka entry incorporate attribution
    to Sangat Contributors (sangat-food-db, CC BY-SA 4.0).
  - Composite Indian cooked dishes carry explicit estimate flags and source metadata.
  - Zero code or bulk data is copied from AGPL-3.0 or unlicensed repositories.

Safety Rules:
  - Never fabricate missing micronutrients (unverified micronutrients remain None).
  - Always return source, serving assumptions, and estimate vs measured status.
  - Check patient allergies before logging or recommending foods.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from app.db.sqlite_db import sqlite_db

NUTRIENT_KEYS = [
    "calories_kcal",
    "protein_g",
    "carbs_g",
    "fat_g",
    "saturated_fat_g",
    "fiber_g",
    "sugar_g",
    "sodium_mg",
    "cholesterol_mg",
    "iron_mg",
    "calcium_mg",
    "potassium_mg",
    "vitamin_c_mg",
]

# Curated Indian-first + international nutrition catalog (values strictly per 100g)
FOOD_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "steamed-white-rice",
        "name": "Steamed White Rice (Cooked)",
        "aliases": ["rice", "chawal", "annam", "bhat", "boiled rice"],
        "region": "indian",
        "category": "grain",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (White rice, cooked, unenriched)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 130.0, "protein_g": 2.7, "carbs_g": 28.2, "fat_g": 0.3,
            "saturated_fat_g": 0.1, "fiber_g": 0.4, "sugar_g": 0.1, "sodium_mg": 1.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.2, "calcium_mg": 10.0, "potassium_mg": 35.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "brown-rice-cooked",
        "name": "Brown Rice (Cooked)",
        "aliases": ["brown rice", "unpolished rice"],
        "region": "indian",
        "category": "grain",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Brown rice, medium-grain, cooked)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 112.0, "protein_g": 2.3, "carbs_g": 23.5, "fat_g": 0.8,
            "saturated_fat_g": 0.2, "fiber_g": 1.8, "sugar_g": 0.2, "sodium_mg": 1.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.5, "calcium_mg": 10.0, "potassium_mg": 79.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "jeera-rice",
        "name": "Jeera Rice (Cumin Rice)",
        "aliases": ["jeera rice", "zeera rice", "cumin rice"],
        "region": "indian",
        "category": "grain",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Estimated cooked composite)",
        "allergens": ["dairy"],
        "per_100g": {
            "calories_kcal": 162.0, "protein_g": 2.8, "carbs_g": 27.5, "fat_g": 4.4,
            "saturated_fat_g": 2.1, "fiber_g": 0.6, "sugar_g": 0.2, "sodium_mg": 240.0,
            "cholesterol_mg": 8.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "curd-rice",
        "name": "Curd Rice (Thayir Sadam)",
        "aliases": ["curd rice", "dahi chawal", "perugu annam", "thayir sadam"],
        "region": "south_indian",
        "category": "grain",
        "serving_unit": "katori",
        "serving_grams_default": 180.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Estimated cooked composite)",
        "allergens": ["dairy"],
        "per_100g": {
            "calories_kcal": 115.0, "protein_g": 3.4, "carbs_g": 18.6, "fat_g": 2.9,
            "saturated_fat_g": 1.6, "fiber_g": 0.4, "sugar_g": 2.1, "sodium_mg": 210.0,
            "cholesterol_mg": 7.0, "iron_mg": None, "calcium_mg": 65.0, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "whole-wheat-roti",
        "name": "Whole Wheat Roti / Chapati (1 medium)",
        "aliases": ["roti", "chapati", "phulka", "pulka", "atta roti"],
        "region": "indian",
        "category": "bread",
        "serving_unit": "piece",
        "serving_grams_default": 35.0,
        "piece_grams": 35.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Whole wheat atta + water, unbuttered)",
        "allergens": ["gluten", "wheat"],
        "per_100g": {
            "calories_kcal": 297.0, "protein_g": 9.8, "carbs_g": 56.4, "fat_g": 3.7,
            "saturated_fat_g": 0.6, "fiber_g": 7.8, "sugar_g": 1.5, "sodium_mg": 190.0,
            "cholesterol_mg": 0.0, "iron_mg": 3.2, "calcium_mg": 28.0, "potassium_mg": 230.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "plain-paratha",
        "name": "Plain Wheat Paratha (1 medium)",
        "aliases": ["paratha", "parantha"],
        "region": "indian",
        "category": "bread",
        "serving_unit": "piece",
        "serving_grams_default": 60.0,
        "piece_grams": 60.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Whole wheat atta + ghee/oil)",
        "allergens": ["gluten", "wheat", "dairy"],
        "per_100g": {
            "calories_kcal": 326.0, "protein_g": 7.6, "carbs_g": 46.0, "fat_g": 12.2,
            "saturated_fat_g": 5.4, "fiber_g": 5.8, "sugar_g": 1.2, "sodium_mg": 310.0,
            "cholesterol_mg": 18.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "steamed-idli",
        "name": "Steamed Idli (1 piece)",
        "aliases": ["idli", "idly"],
        "region": "south_indian",
        "category": "breakfast",
        "serving_unit": "piece",
        "serving_grams_default": 45.0,
        "piece_grams": 45.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Fermented rice + urad dal batter)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 146.0, "protein_g": 4.9, "carbs_g": 29.5, "fat_g": 0.6,
            "saturated_fat_g": 0.1, "fiber_g": 1.4, "sugar_g": 0.4, "sodium_mg": 260.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.9, "calcium_mg": 18.0, "potassium_mg": None, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "plain-dosa",
        "name": "Plain Dosa (1 medium)",
        "aliases": ["dosa", "dosai", "plain dosa"],
        "region": "south_indian",
        "category": "breakfast",
        "serving_unit": "piece",
        "serving_grams_default": 80.0,
        "piece_grams": 80.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Fermented rice/urad batter + cooking oil)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 188.0, "protein_g": 4.6, "carbs_g": 32.8, "fat_g": 4.2,
            "saturated_fat_g": 0.8, "fiber_g": 1.5, "sugar_g": 0.6, "sodium_mg": 295.0,
            "cholesterol_mg": 0.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "masala-dosa",
        "name": "Masala Dosa (1 medium)",
        "aliases": ["masala dosa"],
        "region": "south_indian",
        "category": "breakfast",
        "serving_unit": "piece",
        "serving_grams_default": 150.0,
        "piece_grams": 150.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Dosa + spiced potato filling)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 205.0, "protein_g": 4.3, "carbs_g": 31.2, "fat_g": 6.8,
            "saturated_fat_g": 1.5, "fiber_g": 2.2, "sugar_g": 1.1, "sodium_mg": 360.0,
            "cholesterol_mg": 0.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "dal-tadka",
        "name": "Dal Tadka (Yellow Toor Dal)",
        "aliases": ["dal", "dal tadka", "toor dal", "pappu", "yellow dal"],
        "region": "north_indian",
        "category": "dal",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "Sangat Contributors — sangat-food-db (CC BY-SA 4.0)",
        "allergens": ["dairy"],
        "per_100g": {
            "calories_kcal": 116.0, "protein_g": 6.8, "carbs_g": 18.2, "fat_g": 1.4,
            "saturated_fat_g": 0.7, "fiber_g": 4.1, "sugar_g": 1.1, "sodium_mg": 290.0,
            "cholesterol_mg": 3.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "moong-dal-cooked",
        "name": "Moong Dal (Cooked Plain)",
        "aliases": ["moong dal", "pesarapappu", "green gram dal"],
        "region": "indian",
        "category": "dal",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Estimated cooked split moong)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 105.0, "protein_g": 7.0, "carbs_g": 19.2, "fat_g": 0.4,
            "saturated_fat_g": 0.1, "fiber_g": 4.6, "sugar_g": 1.2, "sodium_mg": 180.0,
            "cholesterol_mg": 0.0, "iron_mg": 1.4, "calcium_mg": 27.0, "potassium_mg": 266.0, "vitamin_c_mg": 1.0,
        },
    },
    {
        "id": "sambar",
        "name": "Vegetable Sambar",
        "aliases": ["sambar", "sambhar"],
        "region": "south_indian",
        "category": "dal",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Toor dal + mixed vegetables + tamarind)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 72.0, "protein_g": 3.4, "carbs_g": 11.2, "fat_g": 1.6,
            "saturated_fat_g": 0.3, "fiber_g": 2.9, "sugar_g": 2.0, "sodium_mg": 275.0,
            "cholesterol_mg": 0.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "palak-paneer",
        "name": "Palak Paneer",
        "aliases": ["palak paneer", "spinach paneer"],
        "region": "north_indian",
        "category": "curry",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Spinach + paneer + spices)",
        "allergens": ["dairy"],
        "per_100g": {
            "calories_kcal": 148.0, "protein_g": 7.4, "carbs_g": 5.8, "fat_g": 10.6,
            "saturated_fat_g": 5.2, "fiber_g": 2.2, "sugar_g": 1.5, "sodium_mg": 320.0,
            "cholesterol_mg": 22.0, "iron_mg": 2.1, "calcium_mg": 165.0, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "rajma-curry",
        "name": "Rajma Masala (Kidney Bean Curry)",
        "aliases": ["rajma", "rajma masala", "kidney beans"],
        "region": "north_indian",
        "category": "curry",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Cooked red kidney beans + tomato-onion gravy)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 124.0, "protein_g": 6.4, "carbs_g": 18.8, "fat_g": 2.5,
            "saturated_fat_g": 0.4, "fiber_g": 5.5, "sugar_g": 1.6, "sodium_mg": 285.0,
            "cholesterol_mg": 0.0, "iron_mg": 2.0, "calcium_mg": 32.0, "potassium_mg": 340.0, "vitamin_c_mg": None,
        },
    },
    {
        "id": "mixed-veg-sabzi",
        "name": "Mixed Vegetable Sabzi",
        "aliases": ["sabzi", "subzi", "mixed veg", "vegetable curry"],
        "region": "indian",
        "category": "vegetable",
        "serving_unit": "katori",
        "serving_grams_default": 135.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Mixed seasonal vegetables + light oil)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 88.0, "protein_g": 2.4, "carbs_g": 10.6, "fat_g": 4.1,
            "saturated_fat_g": 0.6, "fiber_g": 3.2, "sugar_g": 2.8, "sodium_mg": 220.0,
            "cholesterol_mg": 0.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "plain-curd-yogurt",
        "name": "Plain Curd / Dahi (Whole Milk)",
        "aliases": ["curd", "dahi", "yogurt", "perugu"],
        "region": "indian",
        "category": "dairy",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Yogurt, plain, whole milk)",
        "allergens": ["dairy"],
        "per_100g": {
            "calories_kcal": 61.0, "protein_g": 3.5, "carbs_g": 4.7, "fat_g": 3.3,
            "saturated_fat_g": 2.1, "fiber_g": 0.0, "sugar_g": 4.7, "sodium_mg": 46.0,
            "cholesterol_mg": 13.0, "iron_mg": 0.1, "calcium_mg": 121.0, "potassium_mg": 155.0, "vitamin_c_mg": 0.5,
        },
    },
    {
        "id": "boiled-egg",
        "name": "Boiled Egg (1 large)",
        "aliases": ["egg", "boiled egg", "anda"],
        "region": "international",
        "category": "protein",
        "serving_unit": "piece",
        "serving_grams_default": 50.0,
        "piece_grams": 50.0,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Egg, whole, cooked, hard-boiled)",
        "allergens": ["egg"],
        "per_100g": {
            "calories_kcal": 155.0, "protein_g": 12.6, "carbs_g": 1.1, "fat_g": 10.6,
            "saturated_fat_g": 3.3, "fiber_g": 0.0, "sugar_g": 1.1, "sodium_mg": 124.0,
            "cholesterol_mg": 373.0, "iron_mg": 1.2, "calcium_mg": 50.0, "potassium_mg": 126.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "grilled-chicken-breast",
        "name": "Grilled Chicken Breast (Skinless)",
        "aliases": ["chicken", "chicken breast", "grilled chicken"],
        "region": "international",
        "category": "protein",
        "serving_unit": "serving",
        "serving_grams_default": 100.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Chicken, broilers or fryers, breast, meat only, roasted)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 165.0, "protein_g": 31.0, "carbs_g": 0.0, "fat_g": 3.6,
            "saturated_fat_g": 1.0, "fiber_g": 0.0, "sugar_g": 0.0, "sodium_mg": 74.0,
            "cholesterol_mg": 85.0, "iron_mg": 1.0, "calcium_mg": 15.0, "potassium_mg": 256.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "banana-raw",
        "name": "Banana (1 medium)",
        "aliases": ["banana", "kela", "arati"],
        "region": "international",
        "category": "fruit",
        "serving_unit": "piece",
        "serving_grams_default": 118.0,
        "piece_grams": 118.0,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Bananas, raw)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 89.0, "protein_g": 1.1, "carbs_g": 22.8, "fat_g": 0.3,
            "saturated_fat_g": 0.1, "fiber_g": 2.6, "sugar_g": 12.2, "sodium_mg": 1.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.3, "calcium_mg": 5.0, "potassium_mg": 358.0, "vitamin_c_mg": 8.7,
        },
    },
    {
        "id": "apple-raw",
        "name": "Apple (1 medium)",
        "aliases": ["apple", "seb"],
        "region": "international",
        "category": "fruit",
        "serving_unit": "piece",
        "serving_grams_default": 182.0,
        "piece_grams": 182.0,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Apples, raw, with skin)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 52.0, "protein_g": 0.3, "carbs_g": 13.8, "fat_g": 0.2,
            "saturated_fat_g": 0.0, "fiber_g": 2.4, "sugar_g": 10.4, "sodium_mg": 1.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.1, "calcium_mg": 6.0, "potassium_mg": 107.0, "vitamin_c_mg": 4.6,
        },
    },
    {
        "id": "guava-raw",
        "name": "Guava (1 medium)",
        "aliases": ["guava", "amrood", "jama"],
        "region": "indian",
        "category": "fruit",
        "serving_unit": "piece",
        "serving_grams_default": 100.0,
        "piece_grams": 100.0,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Guavas, common, raw)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 68.0, "protein_g": 2.6, "carbs_g": 14.3, "fat_g": 1.0,
            "saturated_fat_g": 0.3, "fiber_g": 5.4, "sugar_g": 8.9, "sodium_mg": 2.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.3, "calcium_mg": 18.0, "potassium_mg": 417.0, "vitamin_c_mg": 228.3,
        },
    },
    {
        "id": "oats-cooked",
        "name": "Oatmeal / Oats Porridge (Cooked in Water)",
        "aliases": ["oats", "oatmeal", "porridge"],
        "region": "international",
        "category": "grain",
        "serving_unit": "cup",
        "serving_grams_default": 234.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Oats, regular and quick, cooked with water)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 71.0, "protein_g": 2.5, "carbs_g": 12.0, "fat_g": 1.5,
            "saturated_fat_g": 0.3, "fiber_g": 1.7, "sugar_g": 0.3, "sodium_mg": 4.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.9, "calcium_mg": 9.0, "potassium_mg": 70.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "toned-milk",
        "name": "Milk (Low-Fat / Toned, 1 glass)",
        "aliases": ["milk", "doodh", "paalu", "toned milk"],
        "region": "indian",
        "category": "dairy",
        "serving_unit": "ml",
        "serving_grams_default": 200.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Milk, lowfat, 1% milkfat)",
        "allergens": ["dairy"],
        "per_100g": {
            "calories_kcal": 42.0, "protein_g": 3.4, "carbs_g": 5.0, "fat_g": 1.0,
            "saturated_fat_g": 0.6, "fiber_g": 0.0, "sugar_g": 5.2, "sodium_mg": 44.0,
            "cholesterol_mg": 5.0, "iron_mg": 0.0, "calcium_mg": 125.0, "potassium_mg": 150.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "almonds-raw",
        "name": "Almonds (Badam, Raw)",
        "aliases": ["almonds", "badam"],
        "region": "indian",
        "category": "nut_seed",
        "serving_unit": "piece",
        "serving_grams_default": 14.0,
        "piece_grams": 1.2,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Nuts, almonds)",
        "allergens": ["tree_nut", "nut"],
        "per_100g": {
            "calories_kcal": 579.0, "protein_g": 21.2, "carbs_g": 21.6, "fat_g": 49.9,
            "saturated_fat_g": 3.8, "fiber_g": 12.5, "sugar_g": 4.4, "sodium_mg": 1.0,
            "cholesterol_mg": 0.0, "iron_mg": 3.7, "calcium_mg": 269.0, "potassium_mg": 733.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "peanut-butter",
        "name": "Peanut Butter (Smooth, Unsalted)",
        "aliases": ["peanut butter", "peanuts"],
        "region": "international",
        "category": "nut_seed",
        "serving_unit": "tbsp",
        "serving_grams_default": 16.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Peanut butter, smooth style)",
        "allergens": ["peanut", "nut"],
        "per_100g": {
            "calories_kcal": 588.0, "protein_g": 25.1, "carbs_g": 19.6, "fat_g": 50.4,
            "saturated_fat_g": 10.3, "fiber_g": 6.0, "sugar_g": 9.2, "sodium_mg": 17.0,
            "cholesterol_mg": 0.0, "iron_mg": 1.9, "calcium_mg": 43.0, "potassium_mg": 649.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "ragi-roti",
        "name": "Ragi Roti / Finger Millet Flatbread (1 medium)",
        "aliases": ["ragi", "ragi roti", "finger millet", "ragi mudde", "nachni"],
        "region": "south_indian",
        "category": "grain",
        "diet_type": "veg",
        "serving_unit": "piece",
        "serving_grams_default": 45.0,
        "piece_grams": 45.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Finger millet flour + water)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 248.0, "protein_g": 5.8, "carbs_g": 51.0, "fat_g": 1.8,
            "saturated_fat_g": 0.3, "fiber_g": 8.2, "sugar_g": 0.8, "sodium_mg": 120.0,
            "cholesterol_mg": 0.0, "iron_mg": 2.9, "calcium_mg": 240.0, "potassium_mg": 280.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "jowar-bhakri",
        "name": "Jowar Bhakri / Sorghum Roti (1 medium)",
        "aliases": ["jowar", "jowar bhakri", "sorghum", "jonna roti"],
        "region": "indian",
        "category": "bread",
        "diet_type": "veg",
        "serving_unit": "piece",
        "serving_grams_default": 50.0,
        "piece_grams": 50.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Sorghum flour + water)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 265.0, "protein_g": 7.8, "carbs_g": 55.0, "fat_g": 1.6,
            "saturated_fat_g": 0.3, "fiber_g": 7.5, "sugar_g": 1.0, "sodium_mg": 95.0,
            "cholesterol_mg": 0.0, "iron_mg": 3.1, "calcium_mg": 20.0, "potassium_mg": 240.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "bajra-roti",
        "name": "Bajra Roti / Pearl Millet Flatbread (1 medium)",
        "aliases": ["bajra", "bajra roti", "pearl millet", "sajja roti"],
        "region": "north_indian",
        "category": "bread",
        "diet_type": "veg",
        "serving_unit": "piece",
        "serving_grams_default": 50.0,
        "piece_grams": 50.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Pearl millet flour + water)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 274.0, "protein_g": 8.4, "carbs_g": 52.0, "fat_g": 3.5,
            "saturated_fat_g": 0.7, "fiber_g": 8.0, "sugar_g": 0.9, "sodium_mg": 110.0,
            "cholesterol_mg": 0.0, "iron_mg": 5.2, "calcium_mg": 32.0, "potassium_mg": 250.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "rasam",
        "name": "Tomato Pepper Rasam",
        "aliases": ["rasam", "charu", "saaru"],
        "region": "south_indian",
        "category": "dal",
        "diet_type": "veg",
        "serving_unit": "katori",
        "serving_grams_default": 150.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Tomato, tamarind, spices)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 32.0, "protein_g": 1.0, "carbs_g": 5.4, "fat_g": 0.8,
            "saturated_fat_g": 0.1, "fiber_g": 1.1, "sugar_g": 1.8, "sodium_mg": 240.0,
            "cholesterol_mg": 0.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": 8.0,
        },
    },
    {
        "id": "palak-spinach-greens",
        "name": "Spinach / Palak Stir-Fry (Leafy Greens)",
        "aliases": ["spinach", "palak", "leafy greens", "keerai", "saag"],
        "region": "indian",
        "category": "vegetable",
        "diet_type": "veg",
        "serving_unit": "katori",
        "serving_grams_default": 120.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "USDA FoodData Central / SUB ROSA Indian Kitchen Reference",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 58.0, "protein_g": 3.1, "carbs_g": 4.2, "fat_g": 3.2,
            "saturated_fat_g": 0.5, "fiber_g": 2.6, "sugar_g": 0.6, "sodium_mg": 180.0,
            "cholesterol_mg": 0.0, "iron_mg": 2.9, "calcium_mg": 110.0, "potassium_mg": 490.0, "vitamin_c_mg": 18.0,
        },
    },
    {
        "id": "moong-dal-khichdi",
        "name": "Moong Dal Khichdi (with Vegetables)",
        "aliases": ["khichdi", "moong dal khichdi", "pongal"],
        "region": "indian",
        "category": "dal",
        "diet_type": "veg",
        "serving_unit": "katori",
        "serving_grams_default": 200.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Moong dal + rice + vegetables)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 118.0, "protein_g": 4.8, "carbs_g": 20.6, "fat_g": 1.6,
            "saturated_fat_g": 0.4, "fiber_g": 2.9, "sugar_g": 0.9, "sodium_mg": 210.0,
            "cholesterol_mg": 0.0, "iron_mg": 1.2, "calcium_mg": 22.0, "potassium_mg": 175.0, "vitamin_c_mg": None,
        },
    },
    {
        "id": "vegetable-dalia",
        "name": "Vegetable Dalia (Broken Wheat Porridge)",
        "aliases": ["dalia", "broken wheat", "lapsi", "godhuma rava"],
        "region": "north_indian",
        "category": "grain",
        "diet_type": "veg",
        "serving_unit": "katori",
        "serving_grams_default": 180.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Cracked wheat + mixed vegetables)",
        "allergens": ["gluten", "wheat"],
        "per_100g": {
            "calories_kcal": 96.0, "protein_g": 3.5, "carbs_g": 17.8, "fat_g": 1.2,
            "saturated_fat_g": 0.2, "fiber_g": 3.6, "sugar_g": 1.2, "sodium_mg": 175.0,
            "cholesterol_mg": 0.0, "iron_mg": 1.4, "calcium_mg": 19.0, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "vegetable-millet-khichdi",
        "name": "Vegetable Millet Khichdi",
        "aliases": ["millet khichdi", "foxtail millet", "bajra khichdi"],
        "region": "indian",
        "category": "grain",
        "diet_type": "veg",
        "serving_unit": "katori",
        "serving_grams_default": 180.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Foxtail millet + moong dal + vegetables)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 112.0, "protein_g": 4.6, "carbs_g": 19.0, "fat_g": 1.8,
            "saturated_fat_g": 0.3, "fiber_g": 3.8, "sugar_g": 0.9, "sodium_mg": 190.0,
            "cholesterol_mg": 0.0, "iron_mg": 1.6, "calcium_mg": 24.0, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "grilled-fish",
        "name": "Grilled Fish Fillet (Rohu / Salmon)",
        "aliases": ["fish", "grilled fish", "rohu", "salmon", "machli"],
        "region": "international",
        "category": "protein",
        "diet_type": "non_veg",
        "serving_unit": "serving",
        "serving_grams_default": 120.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Fish, finfish, baked or broiled)",
        "allergens": ["fish"],
        "per_100g": {
            "calories_kcal": 146.0, "protein_g": 22.5, "carbs_g": 0.0, "fat_g": 5.8,
            "saturated_fat_g": 1.2, "fiber_g": 0.0, "sugar_g": 0.0, "sodium_mg": 72.0,
            "cholesterol_mg": 62.0, "iron_mg": 0.7, "calcium_mg": 18.0, "potassium_mg": 380.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "sprouts-chana",
        "name": "Boiled Moong & Chana Sprouts Salad",
        "aliases": ["sprouts", "chana", "kala chana", "moong sprouts"],
        "region": "indian",
        "category": "dal",
        "diet_type": "veg",
        "serving_unit": "katori",
        "serving_grams_default": 100.0,
        "piece_grams": None,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Sprouted green gram + chickpea)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 98.0, "protein_g": 7.6, "carbs_g": 15.8, "fat_g": 0.8,
            "saturated_fat_g": 0.1, "fiber_g": 5.1, "sugar_g": 1.4, "sodium_mg": 90.0,
            "cholesterol_mg": 0.0, "iron_mg": 2.1, "calcium_mg": 34.0, "potassium_mg": 290.0, "vitamin_c_mg": 12.0,
        },
    },
    {
        "id": "sugary-soft-drink",
        "name": "Sweetened Cola / Sugary Drink",
        "aliases": ["cola", "soda", "sugary drink", "cold drink", "sweetened beverage"],
        "region": "international",
        "category": "beverage",
        "diet_type": "veg",
        "serving_unit": "ml",
        "serving_grams_default": 250.0,
        "piece_grams": None,
        "is_estimate_default": False,
        "source": "USDA FoodData Central (Carbonated beverage, cola)",
        "allergens": [],
        "per_100g": {
            "calories_kcal": 42.0, "protein_g": 0.0, "carbs_g": 10.6, "fat_g": 0.0,
            "saturated_fat_g": 0.0, "fiber_g": 0.0, "sugar_g": 10.6, "sodium_mg": 4.0,
            "cholesterol_mg": 0.0, "iron_mg": 0.0, "calcium_mg": 2.0, "potassium_mg": 2.0, "vitamin_c_mg": 0.0,
        },
    },
    {
        "id": "deep-fried-samosa",
        "name": "Deep-Fried Potato Samosa (1 piece)",
        "aliases": ["samosa", "fried snack", "pakora", "bhajji"],
        "region": "indian",
        "category": "snack",
        "diet_type": "veg",
        "serving_unit": "piece",
        "serving_grams_default": 85.0,
        "piece_grams": 85.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Refined flour pastry + spiced potato, deep-fried)",
        "allergens": ["gluten", "wheat"],
        "per_100g": {
            "calories_kcal": 308.0, "protein_g": 4.8, "carbs_g": 34.0, "fat_g": 17.2,
            "saturated_fat_g": 6.4, "fiber_g": 2.3, "sugar_g": 1.4, "sodium_mg": 420.0,
            "cholesterol_mg": 0.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
    {
        "id": "gulab-jamun",
        "name": "Gulab Jamun / Indian Sweet (1 piece)",
        "aliases": ["gulab jamun", "sweets", "mithai", "laddu", "jalebi"],
        "region": "indian",
        "category": "snack",
        "diet_type": "veg",
        "serving_unit": "piece",
        "serving_grams_default": 50.0,
        "piece_grams": 50.0,
        "is_estimate_default": True,
        "source": "SUB ROSA Indian Kitchen Reference (Milk solids + sugar syrup)",
        "allergens": ["dairy", "gluten"],
        "per_100g": {
            "calories_kcal": 325.0, "protein_g": 4.1, "carbs_g": 52.0, "fat_g": 11.4,
            "saturated_fat_g": 6.8, "fiber_g": 0.4, "sugar_g": 39.0, "sodium_mg": 45.0,
            "cholesterol_mg": 24.0, "iron_mg": None, "calcium_mg": None, "potassium_mg": None, "vitamin_c_mg": None,
        },
    },
]

_NON_VEG_IDS = {"boiled-egg", "grilled-chicken-breast", "grilled-fish"}


def is_non_veg_food(item: Dict[str, Any]) -> bool:
    if item.get("diet_type") == "non_veg":
        return True
    return item.get("id") in _NON_VEG_IDS

_FOOD_BY_ID: Dict[str, Dict[str, Any]] = {item["id"]: item for item in FOOD_CATALOG}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def search_foods(query: str = "", category: str = "", region: str = "", limit: int = 25) -> List[Dict[str, Any]]:
    q = (query or "").strip().lower()
    cat = (category or "").strip().lower()
    reg = (region or "").strip().lower()

    results: List[Dict[str, Any]] = []
    for item in FOOD_CATALOG:
        if cat and item["category"].lower() != cat:
            continue
        if reg and item["region"].lower() != reg:
            continue
        if q:
            haystack = " ".join([item["name"], item["category"], item["region"], *item["aliases"]]).lower()
            if q not in haystack:
                continue
        results.append(item)
        if len(results) >= limit:
            break
    return results


def get_food_by_id(food_id: str) -> Optional[Dict[str, Any]]:
    return _FOOD_BY_ID.get(food_id)


def convert_portion_to_grams(food: Dict[str, Any], quantity: float, unit: str) -> Dict[str, Any]:
    """Deterministically convert supported household/metric units into grams."""
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")
    u = (unit or "g").strip().lower()
    is_estimate = bool(food.get("is_estimate_default", False))

    if u in ("g", "gram", "grams"):
        grams = float(quantity)
        assumption = "Exact gram weight"
    elif u in ("ml", "millilitre", "millilitres", "milliliter", "milliliters"):
        grams = float(quantity)
        is_estimate = True
        assumption = "1 ml approximated as 1 g"
    elif u in ("piece", "pieces", "pc", "pcs"):
        pg = food.get("piece_grams") or food.get("serving_grams_default") or 100.0
        grams = float(quantity) * float(pg)
        is_estimate = True
        assumption = f"1 piece ≈ {pg} g"
    elif u in ("katori", "bowl"):
        kg = food.get("serving_grams_default") if food.get("serving_unit") == "katori" else 150.0
        grams = float(quantity) * float(kg)
        is_estimate = True
        assumption = f"1 {u} ≈ {kg} g"
    elif u in ("cup", "cups"):
        cg = food.get("serving_grams_default") if food.get("serving_unit") == "cup" else 240.0
        grams = float(quantity) * float(cg)
        is_estimate = True
        assumption = f"1 cup ≈ {cg} g"
    elif u in ("tbsp", "tablespoon", "tablespoons"):
        grams = float(quantity) * 15.0
        is_estimate = True
        assumption = "1 tbsp ≈ 15 g"
    elif u in ("tsp", "teaspoon", "teaspoons"):
        grams = float(quantity) * 5.0
        is_estimate = True
        assumption = "1 tsp ≈ 5 g"
    elif u in ("serving", "servings"):
        sg = food.get("serving_grams_default") or 100.0
        grams = float(quantity) * float(sg)
        is_estimate = True
        assumption = f"1 serving ≈ {sg} g"
    else:
        raise ValueError(f"Unsupported unit '{unit}'. Use g, ml, piece, katori, cup, tbsp, tsp, or serving.")

    return {
        "grams_equivalent": round(grams, 2),
        "is_estimate": is_estimate,
        "portion_assumption": assumption,
    }


def calculate_food_nutrition(food_id: str, quantity: float, unit: str = "g") -> Dict[str, Any]:
    food = get_food_by_id(food_id)
    if not food:
        raise KeyError(f"Food '{food_id}' not found in nutrition catalog.")
    portion = convert_portion_to_grams(food, quantity, unit)
    factor = portion["grams_equivalent"] / 100.0

    nutrients: Dict[str, Optional[float]] = {}
    for k in NUTRIENT_KEYS:
        val = food["per_100g"].get(k)
        nutrients[k] = round(float(val) * factor, 2) if val is not None else None

    return {
        "food_id": food["id"],
        "food_name": food["name"],
        "quantity": quantity,
        "unit": unit,
        "grams_equivalent": portion["grams_equivalent"],
        "portion_assumption": portion["portion_assumption"],
        "is_estimate": portion["is_estimate"],
        "source": food["source"],
        "allergens": food.get("allergens", []),
        "nutrients": nutrients,
    }


_DRUG_ALLERGY_KEYWORDS = (
    "penicillin",
    "amoxicillin",
    "ampicillin",
    "sulfa",
    "sulfonamide",
    "aspirin",
    "ibuprofen",
    "nsaid",
    "cephalosporin",
    "codeine",
    "morphine",
    "acetaminophen",
    "paracetamol",
    "statin",
    "metformin",
    "latex",
)


def is_medication_allergy(allergen: str, category: str = "") -> bool:
    cat_l = str(category or "").strip().lower()
    if cat_l in ("medication", "drug", "medicine", "antibiotic"):
        return True
    al_l = str(allergen or "").strip().lower()
    return any(kw in al_l for kw in _DRUG_ALLERGY_KEYWORDS)


def check_food_allergies_for_patient(patient_id: str, allergens: List[str], food_name: str) -> List[str]:
    if not allergens:
        return []
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            "SELECT allergen, category FROM allergies WHERE patient_id = ?",
            (patient_id,),
        ).fetchall()
    patient_allergies = [
        str(r["allergen"]).strip().lower()
        for r in rows
        if r["allergen"] and not is_medication_allergy(r["allergen"], r["category"])
    ]
    warnings: List[str] = []
    for pa in patient_allergies:
        for fa in allergens:
            fa_l = fa.lower()
            if pa in fa_l or fa_l in pa or (pa in ("milk", "lactose") and fa_l == "dairy"):
                warnings.append(f"Allergy alert: '{food_name}' contains {fa}, matching recorded allergy '{pa}'.")
    return sorted(set(warnings))


def calculate_recipe_nutrition(
    ingredients: List[Dict[str, Any]],
    servings: float = 1.0,
    patient_id: Optional[str] = None,
) -> Dict[str, Any]:
    if not ingredients:
        raise ValueError("Recipe must include at least one ingredient.")
    if servings <= 0:
        raise ValueError("Servings must be greater than zero.")

    items: List[Dict[str, Any]] = []
    totals: Dict[str, Optional[float]] = {k: 0.0 for k in NUTRIENT_KEYS}
    missing_micro_notes: set[str] = set()
    all_warnings: List[str] = []
    any_estimate = False

    for entry in ingredients:
        calc = calculate_food_nutrition(
            food_id=str(entry["food_id"]),
            quantity=float(entry["quantity"]),
            unit=str(entry.get("unit") or "g"),
        )
        items.append(calc)
        if calc["is_estimate"]:
            any_estimate = True
        if patient_id:
            all_warnings.extend(check_food_allergies_for_patient(patient_id, calc["allergens"], calc["food_name"]))

        for k in NUTRIENT_KEYS:
            val = calc["nutrients"].get(k)
            if val is None:
                missing_micro_notes.add(k)
            elif totals[k] is not None:
                totals[k] = round(float(totals[k]) + float(val), 2)

    # For micronutrients missing in any ingredient, keep partial sum only if >0 else None
    per_serving: Dict[str, Optional[float]] = {}
    for k in NUTRIENT_KEYS:
        if k in missing_micro_notes and (totals[k] == 0.0):
            totals[k] = None
            per_serving[k] = None
        elif totals[k] is not None:
            per_serving[k] = round(float(totals[k]) / float(servings), 2)
        else:
            per_serving[k] = None

    return {
        "servings": servings,
        "ingredients": items,
        "total_nutrients": totals,
        "per_serving_nutrients": per_serving,
        "is_estimate": any_estimate,
        "allergy_warnings": sorted(set(all_warnings)),
        "partial_micronutrients": sorted(missing_micro_notes),
        "disclaimer": "Calculated deterministically from ingredient weights and catalog values. Household portions are estimates.",
    }


def log_food_entry(
    patient_id: str,
    food_id: str,
    quantity: float,
    unit: str,
    meal_type: str,
    log_date: Optional[str],
    created_by: str,
    notes: str = "",
    image_ref: str = "",
    source_override: Optional[str] = None,
) -> Dict[str, Any]:
    calc = calculate_food_nutrition(food_id=food_id, quantity=quantity, unit=unit)
    food_meta = get_food_by_id(food_id) or {}
    warnings = check_food_allergies_for_patient(patient_id, calc["allergens"], calc["food_name"])
    entry_id = uuid.uuid4().hex
    d_str = log_date or date.today().isoformat()
    ts = _now_iso()
    src_val = source_override or calc["source"]

    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO nutrition_food_logs
               (id, patient_id, log_date, meal_type, food_id, food_name, quantity, unit,
                grams_equivalent, is_estimate, source, nutrients_json, allergy_flags_json,
                created_by, created_at, category, notes, image_ref, confirmed)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
            (
                entry_id, patient_id, d_str, meal_type or "meal",
                calc["food_id"], calc["food_name"], float(quantity), unit,
                calc["grams_equivalent"], 1 if calc["is_estimate"] else 0,
                src_val, json.dumps(calc["nutrients"]), json.dumps(warnings),
                created_by, ts, food_meta.get("category", "meal"), (notes or "")[:300], (image_ref or "")[:300],
            ),
        )
        conn.commit()

    return {
        "id": entry_id,
        "patient_id": patient_id,
        "log_date": d_str,
        "meal_type": meal_type or "meal",
        "category": food_meta.get("category", "meal"),
        "notes": notes or "",
        "image_ref": image_ref or "",
        "confirmed": True,
        **calc,
        "source": src_val,
        "allergy_warnings": warnings,
        "created_at": ts,
    }


def update_food_log_entry(
    patient_id: str,
    entry_id: str,
    quantity: Optional[float] = None,
    unit: Optional[str] = None,
    meal_type: Optional[str] = None,
    notes: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    with sqlite_db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM nutrition_food_logs WHERE id = ? AND patient_id = ?",
            (entry_id, patient_id),
        ).fetchone()
        if not row:
            return None
        new_qty = float(quantity) if quantity is not None else float(row["quantity"])
        new_unit = unit or row["unit"]
        new_meal = meal_type or row["meal_type"]
        new_notes = notes if notes is not None else (row["notes"] or "")
        calc = calculate_food_nutrition(row["food_id"], new_qty, new_unit)
        warnings = check_food_allergies_for_patient(patient_id, calc["allergens"], calc["food_name"])

        conn.execute(
            """UPDATE nutrition_food_logs
               SET quantity = ?, unit = ?, meal_type = ?, grams_equivalent = ?,
                   is_estimate = ?, nutrients_json = ?, allergy_flags_json = ?, notes = ?
               WHERE id = ? AND patient_id = ?""",
            (
                new_qty, new_unit, new_meal, calc["grams_equivalent"],
                1 if calc["is_estimate"] else 0, json.dumps(calc["nutrients"]),
                json.dumps(warnings), new_notes[:300], entry_id, patient_id,
            ),
        )
        conn.commit()
    return {
        "id": entry_id,
        "patient_id": patient_id,
        "log_date": row["log_date"],
        "meal_type": new_meal,
        "food_id": row["food_id"],
        "food_name": row["food_name"],
        "quantity": new_qty,
        "unit": new_unit,
        "grams_equivalent": calc["grams_equivalent"],
        "is_estimate": calc["is_estimate"],
        "nutrients": calc["nutrients"],
        "allergy_warnings": warnings,
        "notes": new_notes[:300],
    }


def get_food_diary_history(patient_id: str, days: int = 7) -> Dict[str, Any]:
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            """SELECT log_date, meal_type, food_id, food_name, quantity, unit, grams_equivalent, nutrients_json, is_estimate, created_at
               FROM nutrition_food_logs
               WHERE patient_id = ?
               ORDER BY log_date DESC, created_at DESC
               LIMIT 150""",
            (patient_id,),
        ).fetchall()

    by_date: Dict[str, Dict[str, Any]] = {}
    food_freq: Dict[str, int] = {}
    for r in rows:
        d = r["log_date"]
        nutrients = json.loads(r["nutrients_json"] or "{}")
        food_freq[r["food_name"]] = food_freq.get(r["food_name"], 0) + 1
        bucket = by_date.setdefault(d, {
            "log_date": d,
            "entry_count": 0,
            "calories_kcal": 0.0,
            "protein_g": 0.0,
            "carbs_g": 0.0,
            "fat_g": 0.0,
            "fiber_g": 0.0,
            "meals": [],
        })
        bucket["entry_count"] += 1
        for k in ("calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g"):
            if nutrients.get(k) is not None:
                bucket[k] = round(bucket[k] + float(nutrients[k]), 2)
        bucket["meals"].append({
            "meal_type": r["meal_type"],
            "food_name": r["food_name"],
            "quantity": r["quantity"],
            "unit": r["unit"],
        })

    dates_sorted = sorted(by_date.keys(), reverse=True)[:days]
    return {
        "patient_id": patient_id,
        "days": [by_date[d] for d in dates_sorted],
        "frequent_foods": [
            {"food_name": k, "count": v}
            for k, v in sorted(food_freq.items(), key=lambda x: x[1], reverse=True)[:8]
        ],
    }


def get_daily_food_log(patient_id: str, log_date: Optional[str] = None) -> Dict[str, Any]:
    d_str = log_date or date.today().isoformat()
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            """SELECT id, patient_id, log_date, meal_type, food_id, food_name, quantity, unit,
                      grams_equivalent, is_estimate, source, nutrients_json, allergy_flags_json, created_at
               FROM nutrition_food_logs
               WHERE patient_id = ? AND log_date = ?
               ORDER BY created_at DESC""",
            (patient_id, d_str),
        ).fetchall()

    entries = []
    totals: Dict[str, float] = {
        "calories_kcal": 0.0, "protein_g": 0.0, "carbs_g": 0.0,
        "fat_g": 0.0, "saturated_fat_g": 0.0, "fiber_g": 0.0,
        "sugar_g": 0.0, "sodium_mg": 0.0, "cholesterol_mg": 0.0,
    }
    for r in rows:
        nutrients = json.loads(r["nutrients_json"] or "{}")
        warnings = json.loads(r["allergy_flags_json"] or "[]")
        for k in totals:
            if nutrients.get(k) is not None:
                totals[k] = round(totals[k] + float(nutrients[k]), 2)
        entries.append({
            "id": r["id"],
            "patient_id": r["patient_id"],
            "log_date": r["log_date"],
            "meal_type": r["meal_type"],
            "food_id": r["food_id"],
            "food_name": r["food_name"],
            "quantity": r["quantity"],
            "unit": r["unit"],
            "grams_equivalent": r["grams_equivalent"],
            "is_estimate": bool(r["is_estimate"]),
            "source": r["source"],
            "nutrients": nutrients,
            "allergy_warnings": warnings,
            "created_at": r["created_at"],
        })

    return {
        "patient_id": patient_id,
        "log_date": d_str,
        "entry_count": len(entries),
        "totals": totals,
        "entries": entries,
    }


def delete_food_log_entry(patient_id: str, entry_id: str) -> bool:
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            "DELETE FROM nutrition_food_logs WHERE id = ? AND patient_id = ?",
            (entry_id, patient_id),
        )
        conn.commit()
        return cur.rowcount > 0
