// Explicit elaborated wrappers (avoids command-line macro truncation on XSim 2018.1).
module tb_p3_e0p0c0; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(0)) u(); endmodule
module tb_p3_e0p0c1; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(1)) u(); endmodule
module tb_p3_e0p1c0; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(0)) u(); endmodule
module tb_p3_e0p1c1; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(1)) u(); endmodule
module tb_p3_e1p0c0; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(0)) u(); endmodule
module tb_p3_e1p0c1; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(1)) u(); endmodule
module tb_p3_e1p1c0; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(0)) u(); endmodule
module tb_p3_e1p1c1; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(1)) u(); endmodule
module tb_p3_stress_e0p0c0; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(0), .STRESS_DEFAULT(1)) u(); endmodule
module tb_p3_stress_e0p0c1; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(1), .STRESS_DEFAULT(1)) u(); endmodule
module tb_p3_stress_e0p1c0; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(0), .STRESS_DEFAULT(1)) u(); endmodule
module tb_p3_stress_e0p1c1; tb_p3_full_base #(.EXP_MODE(0), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(1), .STRESS_DEFAULT(1)) u(); endmodule
module tb_p3_stress_e1p0c0; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(0), .STRESS_DEFAULT(1)) u(); endmodule
module tb_p3_stress_e1p0c1; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(0), .ENABLE_CROSS_Q(1), .STRESS_DEFAULT(1)) u(); endmodule
module tb_p3_stress_e1p1c0; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(0), .STRESS_DEFAULT(1)) u(); endmodule
module tb_p3_stress_e1p1c1; tb_p3_full_base #(.EXP_MODE(1), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(1), .STRESS_DEFAULT(1)) u(); endmodule
