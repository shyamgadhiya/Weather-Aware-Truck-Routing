import { X } from "lucide-react";

interface RulesModalProps {
  open: boolean;
  onClose: () => void;
}

export function RulesModal({ open, onClose }: RulesModalProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-2xl max-w-xl w-full overflow-hidden border border-slate-200">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
          <h2 className="font-bold text-sm text-slate-900">
            Weather Risk, Load Weight & Route Ranking Rules
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-100 text-slate-500"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4 text-xs text-slate-700">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-1.5 pr-2">Condition</th>
                  <th className="py-1.5 px-2">Low</th>
                  <th className="py-1.5 px-2">Moderate</th>
                  <th className="py-1.5 px-2">High</th>
                  <th className="py-1.5 px-2">Severe</th>
                  <th className="py-1.5 pl-2">No Travel</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                <tr>
                  <td className="py-2 pr-2 font-semibold">Wind</td>
                  <td className="py-2 px-2">&lt;25 mph</td>
                  <td className="py-2 px-2">25–34</td>
                  <td className="py-2 px-2">35–44</td>
                  <td className="py-2 px-2">45–54</td>
                  <td className="py-2 pl-2 font-semibold text-rose-800">&ge;55 mph</td>
                </tr>
                <tr>
                  <td className="py-2 pr-2 font-semibold">Rain</td>
                  <td className="py-2 px-2">&lt;0.10 in/hr</td>
                  <td className="py-2 px-2">0.10–0.25</td>
                  <td className="py-2 px-2">0.25–0.50</td>
                  <td className="py-2 px-2">0.50–1.00</td>
                  <td className="py-2 pl-2 font-semibold text-rose-800">&gt;1.00</td>
                </tr>
                <tr>
                  <td className="py-2 pr-2 font-semibold">Snow</td>
                  <td className="py-2 px-2">&lt;0.5 in/hr</td>
                  <td className="py-2 px-2">0.5–1.0</td>
                  <td className="py-2 px-2">1.0–2.0</td>
                  <td className="py-2 px-2">2.0–3.0</td>
                  <td className="py-2 pl-2 font-semibold text-rose-800">&gt;3.0</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 space-y-1">
            <p className="font-bold text-amber-900">Truck Load Wind Rules</p>
            <p>&bull; &ge;55 mph &rarr; <strong>No Travel</strong> for any load</p>
            <p>&bull; 45–54 mph + &gt;30,000 lb &rarr; <strong>No Travel</strong></p>
            <p>&bull; 35–44 mph + &gt;40,000 lb &rarr; <strong>Severe</strong></p>
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-1">
            <p className="font-bold text-slate-900">Route Recommendation Tie-Breakers</p>
            <p>0. Avoid No Travel miles (safety guard over passable routes)</p>
            <p>1. Fewest Severe miles &rarr; 2. Fewest High miles &rarr; 3. Lowest avg risk &rarr; 4. Shortest travel time</p>
          </div>
        </div>
      </div>
    </div>
  );
}
