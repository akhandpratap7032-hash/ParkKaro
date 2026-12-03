"use client";

import React from "react";
import { ParkingSpot } from "../types";
import { MapPin, Car, Bike, AlertTriangle, CheckCircle2, Navigation } from "lucide-react";

interface SpotCardProps {
  spot: ParkingSpot;
  isSelected: boolean;
  vehicleType?: "all" | "car" | "bike";
  onSelect: (spot: ParkingSpot) => void;
  onBook: (spot: ParkingSpot) => void;
  onFindNearest?: (spot: ParkingSpot) => void;
}

export default function SpotCard({
  spot,
  isSelected,
  vehicleType = "all",
  onSelect,
  onBook,
  onFindNearest,
}: SpotCardProps) {
  const isNoParking = spot.rule_type === "NO_PARKING";
  const isPaid = spot.is_paid || Number(spot.price_per_hour) > 0;
  const hasAnySlot = spot.available_car_slots > 0 || spot.available_bike_slots > 0;
  const isVehicleFull =
    vehicleType === "car"
      ? spot.available_car_slots <= 0
      : vehicleType === "bike"
      ? spot.available_bike_slots <= 0
      : !hasAnySlot;
  const isFull = !isNoParking && isVehicleFull;

  const carPercent = spot.total_car_slots > 0 ? Math.min(100, (spot.available_car_slots / spot.total_car_slots) * 100) : 0;
  const bikePercent = spot.total_bike_slots > 0 ? Math.min(100, (spot.available_bike_slots / spot.total_bike_slots) * 100) : 0;

  return (
    <div
      onClick={() => onSelect(spot)}
      className={`group bg-white rounded-xl p-3.5 cursor-pointer transition-all ${
        isSelected
          ? "border-2 border-[#FFCA20] shadow-md"
          : "border border-[#E2E8F0] hover:border-[#FFCA20]/70 hover:shadow-sm"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">{spot.city}</span>
          <h3 className="text-[15px] font-extrabold text-[#111827] leading-snug group-hover:text-[#1C4178] transition-colors">
            {spot.name}
          </h3>
        </div>

        {isNoParking ? (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-50 text-rose-700 border border-rose-200 shrink-0">
            <AlertTriangle className="w-3 h-3" />
            Tow-Away
          </span>
        ) : !isPaid ? (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">
            <CheckCircle2 className="w-3 h-3" />
            Free Street
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">
            <CheckCircle2 className="w-3 h-3" />
            Verified
          </span>
        )}
      </div>

      <div className="flex items-center gap-1 text-xs text-slate-500 mt-0.5 mb-2.5">
        <MapPin className="w-3.5 h-3.5 shrink-0 text-slate-400" />
        <span className="truncate">{spot.address || `${spot.city}, India`}</span>
      </div>

      {!isNoParking ? (
        <div className="grid grid-cols-2 gap-3 mb-3">
          <div>
            <div className="flex items-center justify-between text-[11px] mb-1">
              <span className="flex items-center gap-1 font-medium text-slate-600">
                <Car className="w-3.5 h-3.5 text-slate-500" /> Car
              </span>
              <span className="font-bold text-[#111827]">
                {spot.available_car_slots}/{spot.total_car_slots}
              </span>
            </div>
            <div className="w-full bg-slate-200 rounded-full h-1.5 overflow-hidden">
              <div
                className={`h-full rounded-full transition-all ${
                  spot.available_car_slots > 2 ? "bg-emerald-500" : "bg-[#FFCA20]"
                }`}
                style={{ width: `${carPercent}%` }}
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between text-[11px] mb-1">
              <span className="flex items-center gap-1 font-medium text-slate-600">
                <Bike className="w-3.5 h-3.5 text-slate-500" /> Bike
              </span>
              <span className="font-bold text-[#111827]">
                {spot.available_bike_slots}/{spot.total_bike_slots}
              </span>
            </div>
            <div className="w-full bg-slate-200 rounded-full h-1.5 overflow-hidden">
              <div className="h-full rounded-full bg-[#1C4178] transition-all" style={{ width: `${bikePercent}%` }} />
            </div>
          </div>
        </div>
      ) : (
        <div className="bg-rose-50 border border-rose-200 rounded-lg p-2 mb-2.5 text-xs text-rose-700 font-semibold">
          Strict tow-away zone. Violators fined.
        </div>
      )}

      <div className="flex items-center justify-between gap-3 pt-1">
        {isNoParking ? (
          <span className="text-sm font-black text-rose-600 uppercase">Restricted</span>
        ) : spot.price_per_hour > 0 ? (
          <span className="text-base sm:text-[17px] font-black text-[#111827]">₹{spot.price_per_hour}/hr</span>
        ) : spot.is_paid ? (
          <span className="text-base sm:text-[17px] font-black text-[#111827]">PAID</span>
        ) : (
          <span className="text-base sm:text-[17px] font-black text-[#111827]">FREE</span>
        )}

        {isNoParking || isFull ? (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              if (onFindNearest) onFindNearest(spot);
            }}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold transition-colors"
          >
            <Navigation className="w-3.5 h-3.5 text-[#1C4178]" />
            <span>{isNoParking ? "Find Legal" : "Find Nearest"}</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onBook(spot);
            }}
            className="px-5 py-2 rounded-xl bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] text-xs sm:text-[13px] font-bold shadow-sm transition-all active:scale-[0.98]"
          >
            Book Slot
          </button>
        )}
      </div>
    </div>
  );
}
