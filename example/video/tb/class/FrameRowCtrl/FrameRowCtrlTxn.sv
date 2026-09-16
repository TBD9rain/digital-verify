//==================================================================================================
//
//  Project : Video Verification Platform
//
//  Description
//      video format transaction for timing monitor
//      internal methods:
//          - range comparison
//
//  Additional info
//
//  Author  : TBD9rain
//
//==================================================================================================

class FrameRowCtrlTxn extends uvm_sequence_item;

    //----------
    //  Variable
    //----------

    int unsigned h_total = 0;

    bit de [];
    bit hsync [];
    bit vsync [];

    bit mem_allocated = 0;


    //----------
    //  Registry
    //----------

    `uvm_object_utils(FrameRowCtrlTxn)


    //--------
    //  Method
    //--------

    function new(string name="FrameRowCtrlTxn");
        super.new(name);
    endfunction

    function void do_copy(uvm_object rhs);
        FrameRowCtrlTxn rhs_txn;

        if (!$cast(rhs_txn, rhs)) begin
            `uvm_fatal(get_name(), "do_copy: rhs is not a FrameRowCtrlTxn.")
        end
        super.do_copy(rhs);

        h_total = rhs_txn.h_total;
        de = new[rhs_txn.de.size()] (rhs_txn.de);
        hsync = new[rhs_txn.hsync.size()] (rhs_txn.hsync);
        vsync = new[rhs_txn.vsync.size()] (rhs_txn.vsync);
        mem_allocated = rhs_txn.mem_allocated;
    endfunction

    function bit do_compare(uvm_object rhs, uvm_comparer comparer);
        FrameRowCtrlTxn rhs_txn;

        if (!$cast(rhs_txn, rhs)) begin
            `uvm_error(get_name(), "do_compare: rhs is not a FrameRowCtrlTxn.")
            return 0;
        end
        if (!super.do_compare(rhs, comparer)) begin
            return 0;
        end

        void'(comparer.compare_field_int("h_total", h_total, rhs_txn.h_total, $bits(h_total)));
        compare_bit_array("de", de, rhs_txn.de, comparer);
        compare_bit_array("hsync", hsync, rhs_txn.hsync, comparer);
        compare_bit_array("vsync", vsync, rhs_txn.vsync, comparer);

        //  uvm_comparer (UVM 1.2) exposes its miscompare count as the result field
        return (comparer.result == 0);
    endfunction

    //  compares one row-long control signal; only differing samples are handed to the
    //  comparer, which accumulates the result and honours its own show_max
    function void compare_bit_array(
        string name,
        const ref bit lhs [],
        const ref bit rhs [],
        uvm_comparer comparer);

        int unsigned i;

        void'(comparer.compare_field_int({name, ".size"}, lhs.size(), rhs.size(), 32));
        if (lhs.size() != rhs.size()) begin
            return;
        end
        for (i = 0; i < lhs.size(); i++) begin
            if (lhs[i] != rhs[i]) begin
                void'(comparer.compare_field_int($sformatf("%s[%0d]", name, i),
                    lhs[i], rhs[i], 1));
            end
        end
    endfunction

    //  the single source of this object's text form; do_print reuses it
    function string convert2string();
        return $sformatf("h_total=%0d de.size=%0d hsync.size=%0d vsync.size=%0d",
            h_total, de.size(), hsync.size(), vsync.size());
    endfunction

    function void do_print(uvm_printer printer);
        super.do_print(printer);
        printer.print_string("txn", convert2string());
    endfunction

    function void alloc_mem();
        if (h_total == 0) begin
            `uvm_fatal(get_name(), "Htotal is not set.")
        end
        if (mem_allocated) begin
            `uvm_fatal(get_name(), "Htotal format signal memory has been allocated.")
        end
        de = new[h_total];
        hsync = new[h_total];
        vsync = new[h_total];
        mem_allocated = 1;
    endfunction
endclass

