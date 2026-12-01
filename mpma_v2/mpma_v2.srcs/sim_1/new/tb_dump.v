`timescale 1ns/1ps

module tb_memory_system;

    parameter ADDR_W = 10;
    parameter DATA_W = 32;
    parameter NUM_PORTS = 4;
    parameter PRIORITY_W = 2;
    parameter CLK_PERIOD = 10;
    parameter SIM_CYCLES = 50000;
    
    // Clock and reset
    reg clk;
    reg rst_n;
    
    // Port 0
    reg port0_en, port0_wr;
    reg [ADDR_W-1:0] port0_addr;
    reg [DATA_W-1:0] port0_wdata;
    reg [PRIORITY_W-1:0] port0_priority;
    reg [3:0] port0_burst_len;
    wire [DATA_W-1:0] port0_rdata;
    wire port0_ready;
    
    // Port 1
    reg port1_en, port1_wr;
    reg [ADDR_W-1:0] port1_addr;
    reg [DATA_W-1:0] port1_wdata;
    reg [PRIORITY_W-1:0] port1_priority;
    reg [3:0] port1_burst_len;
    wire [DATA_W-1:0] port1_rdata;
    wire port1_ready;
    
    // Port 2
    reg port2_en, port2_wr;
    reg [ADDR_W-1:0] port2_addr;
    reg [DATA_W-1:0] port2_wdata;
    reg [PRIORITY_W-1:0] port2_priority;
    reg [3:0] port2_burst_len;
    wire [DATA_W-1:0] port2_rdata;
    wire port2_ready;
    
    // Port 3
    reg port3_en, port3_wr;
    reg [ADDR_W-1:0] port3_addr;
    reg [DATA_W-1:0] port3_wdata;
    reg [PRIORITY_W-1:0] port3_priority;
    reg [3:0] port3_burst_len;
    wire [DATA_W-1:0] port3_rdata;
    wire port3_ready;
    
    // Config interface
    reg cfg_en, cfg_wr;
    reg [ADDR_W-1:0] cfg_addr;
    reg [DATA_W-1:0] cfg_wdata;
    wire [DATA_W-1:0] cfg_rdata;
    
    // Read result storage
    reg [DATA_W-1:0] cfg_read_data;
    integer trace_fd;
    integer trace_cycle;
    integer trace_port;
    integer stimulus_fd;
    integer stimulus_fields;
    integer stimulus_values [0:29];
    integer stimulus_first;
    reg [1023:0] trace_path;
    reg [1023:0] stimulus_path;
    reg [4095:0] stimulus_line;
    
    // Per-port loop counters (declared at module scope)
    integer p0_i, p1_i, p2_i, p3_i;
    integer p0_seed, p1_seed, p2_seed, p3_seed;
    
    // DUT
    memory_system_top #(
        .ADDR_W(ADDR_W),
        .DATA_W(DATA_W),
        .NUM_PORTS(NUM_PORTS),
        .PRIORITY_W(PRIORITY_W)
    ) dut (
        .clk(clk),
        .rst_n(rst_n),
        .port0_en(port0_en),
        .port0_wr(port0_wr),
        .port0_addr(port0_addr),
        .port0_wdata(port0_wdata),
        .port0_priority(port0_priority),
        .port0_burst_len(port0_burst_len),
        .port0_rdata(port0_rdata),
        .port0_ready(port0_ready),
        .port1_en(port1_en),
        .port1_wr(port1_wr),
        .port1_addr(port1_addr),
        .port1_wdata(port1_wdata),
        .port1_priority(port1_priority),
        .port1_burst_len(port1_burst_len),
        .port1_rdata(port1_rdata),
        .port1_ready(port1_ready),
        .port2_en(port2_en),
        .port2_wr(port2_wr),
        .port2_addr(port2_addr),
        .port2_wdata(port2_wdata),
        .port2_priority(port2_priority),
        .port2_burst_len(port2_burst_len),
        .port2_rdata(port2_rdata),
        .port2_ready(port2_ready),
        .port3_en(port3_en),
        .port3_wr(port3_wr),
        .port3_addr(port3_addr),
        .port3_wdata(port3_wdata),
        .port3_priority(port3_priority),
        .port3_burst_len(port3_burst_len),
        .port3_rdata(port3_rdata),
        .port3_ready(port3_ready),
        .cfg_en(cfg_en),
        .cfg_wr(cfg_wr),
        .cfg_addr(cfg_addr),
        .cfg_wdata(cfg_wdata),
        .cfg_rdata(cfg_rdata)
    );
    
    // Clock
    initial begin
        clk = 0;
        forever #(CLK_PERIOD/2) clk = ~clk;
    end
    
    // Config write task
    task write_config;
        input [ADDR_W-1:0] addr;
        input [DATA_W-1:0] data;
        begin
            @(negedge clk);
            cfg_en   = 1'b1;
            cfg_wr   = 1'b1;
            cfg_addr = addr;
            cfg_wdata = data;
            @(negedge clk);
            cfg_en   = 1'b0;
            cfg_wr   = 1'b0;
        end
    endtask

    task run_stimulus;
        integer fields_read;
        integer fixed_mode;
        integer fixed_w0, fixed_w1, fixed_w2, fixed_w3;
        begin
            stimulus_fd = $fopen(stimulus_path, "r");
            if (stimulus_fd == 0)
                $fatal(1, "Could not open stimulus file: %0s", stimulus_path);
            fields_read = $fgets(stimulus_line, stimulus_fd);
            stimulus_first = 1;
            while (!$feof(stimulus_fd)) begin
                fields_read = $fscanf(stimulus_fd,
                    "%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d",
                    stimulus_values[0], stimulus_values[1], stimulus_values[2], stimulus_values[3],
                    stimulus_values[4], stimulus_values[5], stimulus_values[6], stimulus_values[7],
                    stimulus_values[8], stimulus_values[9], stimulus_values[10], stimulus_values[11],
                    stimulus_values[12], stimulus_values[13], stimulus_values[14], stimulus_values[15],
                    stimulus_values[16], stimulus_values[17], stimulus_values[18], stimulus_values[19],
                    stimulus_values[20], stimulus_values[21], stimulus_values[22], stimulus_values[23],
                    stimulus_values[24], stimulus_values[25], stimulus_values[26], stimulus_values[27],
                    stimulus_values[28], stimulus_values[29]);
                if (fields_read == 30) begin
                    if (stimulus_first) begin
                        fixed_mode = stimulus_values[1];
                        fixed_w0 = stimulus_values[2];
                        fixed_w1 = stimulus_values[3];
                        fixed_w2 = stimulus_values[4];
                        fixed_w3 = stimulus_values[5];
                        write_config(10'h300, fixed_mode);
                        write_config(10'h314, fixed_w0);
                        write_config(10'h318, fixed_w1);
                        write_config(10'h31C, fixed_w2);
                        write_config(10'h320, fixed_w3);
                        if ($test$plusargs("CFG_PRIORITY_INVERT")) begin
                            write_config(10'h304, 32'd0);
                            write_config(10'h308, 32'd1);
                            write_config(10'h30C, 32'd2);
                            write_config(10'h310, 32'd3);
                        end
                        stimulus_first = 0;
                    end else if (stimulus_values[1] != fixed_mode ||
                                 stimulus_values[2] != fixed_w0 ||
                                 stimulus_values[3] != fixed_w1 ||
                                 stimulus_values[4] != fixed_w2 ||
                                 stimulus_values[5] != fixed_w3) begin
                        $fatal(1, "Mode and weights must remain constant in one stimulus file");
                    end

                    @(negedge clk);
                    port0_en = stimulus_values[6];  port0_wr = stimulus_values[7];
                    port0_addr = stimulus_values[8]; port0_wdata = stimulus_values[9];
                    port0_priority = stimulus_values[10]; port0_burst_len = stimulus_values[11];
                    port1_en = stimulus_values[12]; port1_wr = stimulus_values[13];
                    port1_addr = stimulus_values[14]; port1_wdata = stimulus_values[15];
                    port1_priority = stimulus_values[16]; port1_burst_len = stimulus_values[17];
                    port2_en = stimulus_values[18]; port2_wr = stimulus_values[19];
                    port2_addr = stimulus_values[20]; port2_wdata = stimulus_values[21];
                    port2_priority = stimulus_values[22]; port2_burst_len = stimulus_values[23];
                    port3_en = stimulus_values[24]; port3_wr = stimulus_values[25];
                    port3_addr = stimulus_values[26]; port3_wdata = stimulus_values[27];
                    port3_priority = stimulus_values[28]; port3_burst_len = stimulus_values[29];
                end else if (!($feof(stimulus_fd) && (fields_read == 0 || fields_read == -1))) begin
                    $fatal(1, "Malformed stimulus CSV row (%0d fields)", fields_read);
                end
            end
            $fclose(stimulus_fd);
            @(negedge clk);
            port0_en = 0; port1_en = 0; port2_en = 0; port3_en = 0;
            repeat (50) @(posedge clk);
        end
    endtask
    
    // Config read task
    task read_config;
        input [ADDR_W-1:0] addr;
        begin
            @(negedge clk);
            cfg_en   = 1'b1;
            cfg_wr   = 1'b0;
            cfg_addr = addr;
            @(negedge clk);
            cfg_read_data = cfg_rdata;
            cfg_en   = 1'b0;
        end
    endtask
    
    // Display metrics task
    task display_metrics;
        begin
            $display("\n========== PERFORMANCE METRICS ==========");
            
            read_config(10'h328);
            $display("Total Cycles:          %0d", cfg_read_data);
            read_config(10'h32C);
            $display("Active Cycles:         %0d", cfg_read_data);
            read_config(10'h330);
            $display("Memory Utilization:    %0d%%", cfg_read_data);
            
            $display("\n--- Port 0 Statistics ---");
            read_config(10'h340); $display("  Transactions:  %0d", cfg_read_data);
            read_config(10'h350); $display("  Avg Latency:   %0d cycles", cfg_read_data);
            read_config(10'h360); $display("  Conflicts:     %0d", cfg_read_data);
            read_config(10'h370); $display("  Stall Cycles:  %0d", cfg_read_data);
            
            $display("\n--- Port 1 Statistics ---");
            read_config(10'h344); $display("  Transactions:  %0d", cfg_read_data);
            read_config(10'h354); $display("  Avg Latency:   %0d cycles", cfg_read_data);
            read_config(10'h364); $display("  Conflicts:     %0d", cfg_read_data);
            read_config(10'h374); $display("  Stall Cycles:  %0d", cfg_read_data);
            
            $display("\n--- Port 2 Statistics ---");
            read_config(10'h348); $display("  Transactions:  %0d", cfg_read_data);
            read_config(10'h358); $display("  Avg Latency:   %0d cycles", cfg_read_data);
            read_config(10'h368); $display("  Conflicts:     %0d", cfg_read_data);
            read_config(10'h378); $display("  Stall Cycles:  %0d", cfg_read_data);
            
            $display("\n--- Port 3 Statistics ---");
            read_config(10'h34C); $display("  Transactions:  %0d", cfg_read_data);
            read_config(10'h35C); $display("  Avg Latency:   %0d cycles", cfg_read_data);
            read_config(10'h36C); $display("  Conflicts:     %0d", cfg_read_data);
            read_config(10'h37C); $display("  Stall Cycles:  %0d", cfg_read_data);
            
            $display("==========================================\n");
        end
    endtask
    
    // Direct internal dump (bypass config registers)
    task display_internal_dump;
        begin
            $display("\n========== DIRECT INTERNAL DUMP ==========");
            $display("perf_mon.total_cycles:          %0d", dut.perf_mon.total_cycles);
            $display("perf_mon.active_cycles:         %0d", dut.perf_mon.active_cycles);
            $display("perf_mon.mem_util:              %0d%%", dut.perf_mon.memory_utilization_percent);
            $display("perf_mon.transaction_count_0:   %0d", dut.perf_mon.transaction_count_0);
            $display("perf_mon.transaction_count_1:   %0d", dut.perf_mon.transaction_count_1);
            $display("perf_mon.transaction_count_2:   %0d", dut.perf_mon.transaction_count_2);
            $display("perf_mon.transaction_count_3:   %0d", dut.perf_mon.transaction_count_3);
            $display("perf_mon.avg_latency_0:         %0d", dut.perf_mon.avg_latency_0);
            $display("perf_mon.avg_latency_1:         %0d", dut.perf_mon.avg_latency_1);
            $display("perf_mon.avg_latency_2:         %0d", dut.perf_mon.avg_latency_2);
            $display("perf_mon.avg_latency_3:         %0d", dut.perf_mon.avg_latency_3);
            $display("perf_mon.conflict_count_0:      %0d", dut.perf_mon.conflict_count_0);
            $display("perf_mon.conflict_count_1:      %0d", dut.perf_mon.conflict_count_1);
            $display("perf_mon.conflict_count_2:      %0d", dut.perf_mon.conflict_count_2);
            $display("perf_mon.conflict_count_3:      %0d", dut.perf_mon.conflict_count_3);
            $display("perf_mon.stall_cycles_0:        %0d", dut.perf_mon.stall_cycles_0);
            $display("perf_mon.stall_cycles_1:        %0d", dut.perf_mon.stall_cycles_1);
            $display("perf_mon.stall_cycles_2:        %0d", dut.perf_mon.stall_cycles_2);
            $display("perf_mon.stall_cycles_3:        %0d", dut.perf_mon.stall_cycles_3);
            $display("==========================================\n");
        end
    endtask
    
    // =============================================
    // PORT TRAFFIC GENERATORS
    // Each port has its own always block - no fork,
    // no shared task, no race conditions.
    // Controlled by these signals:
    // =============================================
    reg  [1:0]  test_phase;       // 0=idle, 1=test1, 2=test2, 3=test3, 4=test4
    reg         start_traffic;    // Pulse to start current test
    reg         traffic_done_0, traffic_done_1, traffic_done_2, traffic_done_3;
    reg  [7:0]  num_trans;        // How many transactions per port this test
    reg  [1:0]  port0_pri_cfg, port1_pri_cfg, port2_pri_cfg, port3_pri_cfg;
    reg  [3:0]  burst_cfg;        // Burst length for this test
    reg  [3:0]  rate_cfg;         // Cycles between transactions
    
    // Port 0 traffic generator
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            port0_en <= 1'b0;
            traffic_done_0 <= 1'b0;
            p0_i <= 0;
            p0_seed <= 1111;
        end else begin
            if (start_traffic) begin
                p0_i <= 0;
                traffic_done_0 <= 1'b0;
            end else if (!traffic_done_0 && test_phase != 2'd0) begin
                if (p0_i >= num_trans) begin
                    port0_en <= 1'b0;
                    traffic_done_0 <= 1'b1;
                end else begin
                    // Simple counter-based pacing
                    if (p0_i[1:0] == rate_cfg[1:0] || rate_cfg == 0) begin
                        port0_en      <= 1'b1;
                        port0_wr      <= p0_seed[0];
                        port0_addr    <= p0_seed[9:0] ^ p0_i[9:0];
                        port0_wdata   <= {p0_i[7:0], 8'hAA, 8'hBB, 8'hCC};
                        port0_priority <= port0_pri_cfg;
                        port0_burst_len <= burst_cfg;
                        p0_seed       <= p0_seed * 32'd1103515245 + 32'd12345;
                        p0_i          <= p0_i + 1;
                    end else begin
                        port0_en <= 1'b0;
                    end
                end
            end else begin
                port0_en <= 1'b0;
            end
        end
    end
    
    // Port 1 traffic generator
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            port1_en <= 1'b0;
            traffic_done_1 <= 1'b0;
            p1_i <= 0;
            p1_seed <= 2222;
        end else begin
            if (start_traffic) begin
                p1_i <= 0;
                traffic_done_1 <= 1'b0;
            end else if (!traffic_done_1 && test_phase != 2'd0) begin
                if (p1_i >= num_trans) begin
                    port1_en <= 1'b0;
                    traffic_done_1 <= 1'b1;
                end else begin
                    if (p1_i[1:0] == rate_cfg[1:0] || rate_cfg == 0) begin
                        port1_en      <= 1'b1;
                        port1_wr      <= p1_seed[0];
                        port1_addr    <= p1_seed[9:0] ^ p1_i[9:0];
                        port1_wdata   <= {p1_i[7:0], 8'h11, 8'h22, 8'h33};
                        port1_priority <= port1_pri_cfg;
                        port1_burst_len <= burst_cfg;
                        p1_seed       <= p1_seed * 32'd1103515245 + 32'd12345;
                        p1_i          <= p1_i + 1;
                    end else begin
                        port1_en <= 1'b0;
                    end
                end
            end else begin
                port1_en <= 1'b0;
            end
        end
    end
    
    // Port 2 traffic generator
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            port2_en <= 1'b0;
            traffic_done_2 <= 1'b0;
            p2_i <= 0;
            p2_seed <= 3333;
        end else begin
            if (start_traffic) begin
                p2_i <= 0;
                traffic_done_2 <= 1'b0;
            end else if (!traffic_done_2 && test_phase != 2'd0) begin
                if (p2_i >= num_trans) begin
                    port2_en <= 1'b0;
                    traffic_done_2 <= 1'b1;
                end else begin
                    if (p2_i[1:0] == rate_cfg[1:0] || rate_cfg == 0) begin
                        port2_en      <= 1'b1;
                        port2_wr      <= p2_seed[0];
                        port2_addr    <= p2_seed[9:0] ^ p2_i[9:0];
                        port2_wdata   <= {p2_i[7:0], 8'h44, 8'h55, 8'h66};
                        port2_priority <= port2_pri_cfg;
                        port2_burst_len <= burst_cfg;
                        p2_seed       <= p2_seed * 32'd1103515245 + 32'd12345;
                        p2_i          <= p2_i + 1;
                    end else begin
                        port2_en <= 1'b0;
                    end
                end
            end else begin
                port2_en <= 1'b0;
            end
        end
    end
    
    // Port 3 traffic generator
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            port3_en <= 1'b0;
            traffic_done_3 <= 1'b0;
            p3_i <= 0;
            p3_seed <= 4444;
        end else begin
            if (start_traffic) begin
                p3_i <= 0;
                traffic_done_3 <= 1'b0;
            end else if (!traffic_done_3 && test_phase != 2'd0) begin
                if (p3_i >= num_trans) begin
                    port3_en <= 1'b0;
                    traffic_done_3 <= 1'b1;
                end else begin
                    if (p3_i[1:0] == rate_cfg[1:0] || rate_cfg == 0) begin
                        port3_en      <= 1'b1;
                        port3_wr      <= p3_seed[0];
                        port3_addr    <= p3_seed[9:0] ^ p3_i[9:0];
                        port3_wdata   <= {p3_i[7:0], 8'h77, 8'h88, 8'h99};
                        port3_priority <= port3_pri_cfg;
                        port3_burst_len <= burst_cfg;
                        p3_seed       <= p3_seed * 32'd1103515245 + 32'd12345;
                        p3_i          <= p3_i + 1;
                    end else begin
                        port3_en <= 1'b0;
                    end
                end
            end else begin
                port3_en <= 1'b0;
            end
        end
    end
    
    // Wait for all 4 ports to finish
    task wait_traffic_done;
        begin
            while (!(traffic_done_0 && traffic_done_1 && traffic_done_2 && traffic_done_3))
                @(posedge clk);
            // Extra settle time for pipeline to flush
            repeat(50) @(posedge clk);
            test_phase <= 2'd0;
        end
    endtask
    
    // Launch traffic: set config, pulse start, wait done
    task run_test;
        input [7:0] n_trans;
        input [3:0] burst;
        input [3:0] rate;
        input [1:0] p0_pri, p1_pri, p2_pri, p3_pri;
        begin
            num_trans       <= n_trans;
            burst_cfg       <= burst;
            rate_cfg        <= rate;
            port0_pri_cfg   <= p0_pri;
            port1_pri_cfg   <= p1_pri;
            port2_pri_cfg   <= p2_pri;
            port3_pri_cfg   <= p3_pri;
            @(negedge clk);
            test_phase      <= 2'd1;
            start_traffic   <= 1'b1;
            @(negedge clk);
            start_traffic   <= 1'b0;
            wait_traffic_done;
        end
    endtask
    
    // =============================================
    // MAIN TEST SEQUENCE
    // =============================================
    initial begin
        // Init
        rst_n = 0;
        cfg_en = 0; cfg_wr = 0;
        cfg_addr = 0; cfg_wdata = 0;
        test_phase = 0;
        start_traffic = 0;
        num_trans = 0;
        burst_cfg = 0;
        rate_cfg = 0;
        port0_pri_cfg = 0; port1_pri_cfg = 0;
        port2_pri_cfg = 0; port3_pri_cfg = 0;
        port0_wr = 0; port1_wr = 0; port2_wr = 0; port3_wr = 0;
        port0_addr = 0; port1_addr = 0; port2_addr = 0; port3_addr = 0;
        port0_wdata = 0; port1_wdata = 0; port2_wdata = 0; port3_wdata = 0;
        port0_priority = 0; port1_priority = 0; port2_priority = 0; port3_priority = 0;
        port0_burst_len = 0; port1_burst_len = 0; port2_burst_len = 0; port3_burst_len = 0;
        
        #(CLK_PERIOD * 10);
        rst_n = 1;
        #(CLK_PERIOD * 5);
        
        if ($value$plusargs("STIMULUS=%s", stimulus_path)) begin
            run_stimulus();
            $finish;
        end else begin
        $display("========================================");
        $display("  QoS Memory System - Full Test Suite");
        $display("========================================\n");
        
        // --------------------------------------------------
        // TEST 1: Priority-Based Arbitration
        // --------------------------------------------------
        $display("TEST 1: Priority-Based Arbitration");
        $display("  Config: P0=0(lowest), P1=1, P2=2, P3=3(highest)");
        $display("  Expected: P3 gets most transactions\n");
        
        write_config(10'h300, 32'h00000000);  // arbiter_mode = priority
        write_config(10'h304, 32'h00000000);  // P0 pri = 0
        write_config(10'h308, 32'h00000001);  // P1 pri = 1
        write_config(10'h30C, 32'h00000002);  // P2 pri = 2
        write_config(10'h310, 32'h00000003);  // P3 pri = 3
        write_config(10'h324, 32'h00000001);  // Reset counters
        #(CLK_PERIOD * 5);
        
        // 200 transactions per port, no burst, rate=1 (every cycle)
        run_test(8'd200, 4'd0, 4'd0, 2'd0, 2'd1, 2'd2, 2'd3);
        
        $display("--- TEST 1 RESULTS (via config regs) ---");
        display_metrics();
        $display("--- TEST 1 RESULTS (direct dump) ---");
        display_internal_dump();
        
        // --------------------------------------------------
        // TEST 2: Round-Robin Arbitration
        // --------------------------------------------------
        $display("TEST 2: Round-Robin Arbitration");
        $display("  Config: All ports equal");
        $display("  Expected: ~equal transactions across all ports\n");
        
        write_config(10'h300, 32'h00000001);  // arbiter_mode = round-robin
        write_config(10'h324, 32'h00000001);  // Reset counters
        #(CLK_PERIOD * 5);
        
        run_test(8'd200, 4'd0, 4'd0, 2'd0, 2'd0, 2'd0, 2'd0);
        
        $display("--- TEST 2 RESULTS (via config regs) ---");
        display_metrics();
        $display("--- TEST 2 RESULTS (direct dump) ---");
        display_internal_dump();
        
        // --------------------------------------------------
        // TEST 3: Weighted Fair Queuing
        // --------------------------------------------------
        $display("TEST 3: Weighted Fair Queuing");
        $display("  Weights: P0=8, P1=4, P2=2, P3=1");
        $display("  Expected: ratio ~8:4:2:1\n");
        
        write_config(10'h300, 32'h00000002);  // arbiter_mode = weighted
        write_config(10'h314, 32'h00000008);  // P0 weight = 8
        write_config(10'h318, 32'h00000004);  // P1 weight = 4
        write_config(10'h31C, 32'h00000002);  // P2 weight = 2
        write_config(10'h320, 32'h00000001);  // P3 weight = 1
        write_config(10'h324, 32'h00000001);  // Reset counters
        #(CLK_PERIOD * 5);
        
        run_test(8'd200, 4'd0, 4'd0, 2'd0, 2'd0, 2'd0, 2'd0);
        
        $display("--- TEST 3 RESULTS (via config regs) ---");
        display_metrics();
        $display("--- TEST 3 RESULTS (direct dump) ---");
        display_internal_dump();
        
        // --------------------------------------------------
        // TEST 4: Burst Transactions
        // --------------------------------------------------
        $display("TEST 4: Burst Transactions");
        $display("  All ports send 8-beat bursts");
        $display("  Expected: high utilization\n");
        
        write_config(10'h300, 32'h00000001);  // round-robin for fairness
        write_config(10'h324, 32'h00000001);  // Reset counters
        #(CLK_PERIOD * 5);
        
        // burst_len = 7 means 8 beats
        run_test(8'd100, 4'd7, 4'd0, 2'd0, 2'd0, 2'd0, 2'd0);
        
        $display("--- TEST 4 RESULTS (via config regs) ---");
        display_metrics();
        $display("--- TEST 4 RESULTS (direct dump) ---");
        display_internal_dump();
        
        // --------------------------------------------------
        // DONE
        // --------------------------------------------------
        $display("========================================");
        $display("  All Tests Complete!");
        $display("========================================\n");
        
        #(CLK_PERIOD * 50);
        $finish;
        end
    end

    initial begin
        trace_path = "trace.txt";
        if (!$value$plusargs("TRACE=%s", trace_path))
            trace_path = "trace.txt";
        trace_fd = $fopen(trace_path, "w");
        if (trace_fd == 0)
            $fatal(1, "Could not open trace output: %0s", trace_path);
        $fwrite(trace_fd,
            {"cycle,rst_n,p0_en,p0_wr,p0_addr,p0_wdata,p0_priority,p0_burst_len,",
             "p1_en,p1_wr,p1_addr,p1_wdata,p1_priority,p1_burst_len,",
             "p2_en,p2_wr,p2_addr,p2_wdata,p2_priority,p2_burst_len,",
             "p3_en,p3_wr,p3_addr,p3_wdata,p3_priority,p3_burst_len,",
             "cfg_en,cfg_wr,cfg_addr,cfg_wdata,arbiter_mode,bram_en,bram_wr,bram_addr,bram_wdata,selected_port,granted_valid,port_priority_cfg_0,port_priority_cfg_1,port_priority_cfg_2,port_priority_cfg_3,",
             "port_weight_0,port_ready_0,req_valid_0,req_wr_0,req_addr_0,req_wdata_0,req_priority_0,req_burst_len_0,resp_valid_0,req_ready_0,",
             "port_weight_1,port_ready_1,req_valid_1,req_wr_1,req_addr_1,req_wdata_1,req_priority_1,req_burst_len_1,resp_valid_1,req_ready_1,",
             "port_weight_2,port_ready_2,req_valid_2,req_wr_2,req_addr_2,req_wdata_2,req_priority_2,req_burst_len_2,resp_valid_2,req_ready_2,",
             "port_weight_3,port_ready_3,req_valid_3,req_wr_3,req_addr_3,req_wdata_3,req_priority_3,req_burst_len_3,resp_valid_3,req_ready_3,"});
        $fwrite(trace_fd,
            "total_cycles,active_cycles,transaction_count_0,transaction_count_1,transaction_count_2,transaction_count_3,avg_latency_0,avg_latency_1,avg_latency_2,avg_latency_3,conflict_count_0,conflict_count_1,conflict_count_2,conflict_count_3,stall_cycles_0,stall_cycles_1,stall_cycles_2,stall_cycles_3,memory_utilization_percent\n");
        trace_cycle = 0;
        forever begin
            @(negedge clk);
            #1;
            $fwrite(trace_fd, "%0d,%0d", trace_cycle, rst_n);
            for (trace_port = 0; trace_port < 4; trace_port = trace_port + 1) begin
                case (trace_port)
                    0: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d", port0_en, port0_wr, port0_addr, port0_wdata, port0_priority, port0_burst_len);
                    1: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d", port1_en, port1_wr, port1_addr, port1_wdata, port1_priority, port1_burst_len);
                    2: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d", port2_en, port2_wr, port2_addr, port2_wdata, port2_priority, port2_burst_len);
                    3: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d", port3_en, port3_wr, port3_addr, port3_wdata, port3_priority, port3_burst_len);
                endcase
            end
            $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                cfg_en, cfg_wr, cfg_addr, cfg_wdata, dut.arbiter_mode,
                dut.bram_en, dut.bram_wr, dut.bram_addr, dut.bram_wdata,
                dut.selected_port, dut.granted_valid);
            $fwrite(trace_fd, ",%0d,%0d,%0d,%0d",
                dut.port_priority_0, dut.port_priority_1,
                dut.port_priority_2, dut.port_priority_3);
            for (trace_port = 0; trace_port < 4; trace_port = trace_port + 1) begin
                case (trace_port)
                    0: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                        dut.port_weight_0, port0_ready, dut.req_valid[0], dut.req_wr[0],
                        dut.req_addr[0*ADDR_W +: ADDR_W], dut.req_wdata[0*DATA_W +: DATA_W],
                        dut.req_priority[0*PRIORITY_W +: PRIORITY_W], dut.req_burst_len[0*4 +: 4],
                        dut.resp_valid[0], dut.req_ready[0]);
                    1: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                        dut.port_weight_1, port1_ready, dut.req_valid[1], dut.req_wr[1],
                        dut.req_addr[1*ADDR_W +: ADDR_W], dut.req_wdata[1*DATA_W +: DATA_W],
                        dut.req_priority[1*PRIORITY_W +: PRIORITY_W], dut.req_burst_len[1*4 +: 4],
                        dut.resp_valid[1], dut.req_ready[1]);
                    2: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                        dut.port_weight_2, port2_ready, dut.req_valid[2], dut.req_wr[2],
                        dut.req_addr[2*ADDR_W +: ADDR_W], dut.req_wdata[2*DATA_W +: DATA_W],
                        dut.req_priority[2*PRIORITY_W +: PRIORITY_W], dut.req_burst_len[2*4 +: 4],
                        dut.resp_valid[2], dut.req_ready[2]);
                    3: $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                        dut.port_weight_3, port3_ready, dut.req_valid[3], dut.req_wr[3],
                        dut.req_addr[3*ADDR_W +: ADDR_W], dut.req_wdata[3*DATA_W +: DATA_W],
                        dut.req_priority[3*PRIORITY_W +: PRIORITY_W], dut.req_burst_len[3*4 +: 4],
                        dut.resp_valid[3], dut.req_ready[3]);
                endcase
            end
            $fwrite(trace_fd, ",%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d\n",
                dut.total_cycles, dut.active_cycles,
                dut.transaction_count_0, dut.transaction_count_1,
                dut.transaction_count_2, dut.transaction_count_3,
                dut.avg_latency_0, dut.avg_latency_1,
                dut.avg_latency_2, dut.avg_latency_3,
                dut.conflict_count_0, dut.conflict_count_1,
                dut.conflict_count_2, dut.conflict_count_3,
                dut.stall_cycles_0, dut.stall_cycles_1,
                dut.stall_cycles_2, dut.stall_cycles_3,
                dut.memory_utilization_percent);
            trace_cycle = trace_cycle + 1;
        end
    end
    
    // Timeout
    initial begin
        #(CLK_PERIOD * SIM_CYCLES);
        $display("ERROR: Simulation timeout!");
        $finish;
    end
    
    // Waveform dump
    initial begin
        if (!$test$plusargs("NO_VCD")) begin
            $dumpfile("memory_system.vcd");
            $dumpvars(0, tb_memory_system);
        end
    end

endmodule