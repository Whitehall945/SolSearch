#include "sat/sat_solver.h"
using namespace sat;

void solver::inc_activity(bool_var v) {
unsigned &act = m_activity[v];
        unsigned old_act = act;
        unsigned increment = m_activity_inc + (act >> 16) + (act >> 20) - (act >> 24) + (act >> 28);
        act += increment;
    
        // Dynamic overflow check with exponential scaling threshold
        if (act > (1 << 24) + (act >> 10)) {
            rescale_activity();
        }
    
        // Enhanced queue update condition based on relative change and activity decay
        if ((act - old_act) > (old_act >> 10) && (act > (old_act + (old_act >> 12)))) {
            m_case_split_queue.activity_increased_eh(v);
        }
}