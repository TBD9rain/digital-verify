//==================================================================================================
//
//  Project : Video Verification Platform
//
//  Description
//
//  Additional info
//
//  Author  : TBD9rain
//
//==================================================================================================

class FrameRowCtrlEnv #(
    parameter int DATA_WIDTH = 8,
    parameter int PIXEL_PER_CLOCK = 1
) extends uvm_env;

    `uvm_component_param_utils(FrameRowCtrlEnv #(DATA_WIDTH, PIXEL_PER_CLOCK))

    //  variable definition
    typedef FrameRowCtrlTxn TXN;

    VideoConfig #(DATA_WIDTH, PIXEL_PER_CLOCK) video_cfg;

    FrameRowCtrlOutAgt #(DATA_WIDTH, PIXEL_PER_CLOCK) oagt;
    FrameRowCtrlRefMdl #(DATA_WIDTH, PIXEL_PER_CLOCK) mdl;
    FrameRowCtrlScb scb;

    bit scb_en = 0;

    uvm_tlm_analysis_fifo #(TXN) oagt_scb_fifo;
    uvm_tlm_fifo #(TXN) mdl_scb_fifo;

    function new(string name="FrameRowCtrlEnv", uvm_component parent=null);
        super.new(name, parent);
    endfunction

    function void build_phase(uvm_phase phase);
        super.build_phase(phase);

        if (!uvm_config_db #(VideoConfig #(DATA_WIDTH, PIXEL_PER_CLOCK))::get(this, "", "video_cfg", video_cfg)) begin
            `uvm_fatal("FrameRowCtrlEnv", "video configuration is not set.")
        end
        scb_en = video_cfg.scb_en;

        oagt = FrameRowCtrlOutAgt #(DATA_WIDTH, PIXEL_PER_CLOCK)::type_id::create("oagt", this);
        uvm_config_db #(VideoConfig #(DATA_WIDTH, PIXEL_PER_CLOCK))::set(this, "oagt", "video_cfg", video_cfg);

        if (!scb_en) begin
            return;
        end

        mdl = FrameRowCtrlRefMdl #(DATA_WIDTH, PIXEL_PER_CLOCK)::type_id::create("mdl", this);
        scb = FrameRowCtrlScb::type_id::create("scb", this);
        uvm_config_db #(VideoConfig #(DATA_WIDTH, PIXEL_PER_CLOCK))::set(this, "mdl", "video_cfg", video_cfg);

        oagt_scb_fifo = new("oagt_scb_fifo", this);
        mdl_scb_fifo = new("mdl_scb_fifo", this);
    endfunction

    function void connect_phase(uvm_phase phase);
        super.connect_phase(phase);

        if (!scb_en) begin
            return;
        end

        oagt.ap.connect(oagt_scb_fifo.analysis_export);
        scb.omon_getp.connect(oagt_scb_fifo.blocking_get_export);

        mdl.scb_putp.connect(mdl_scb_fifo.blocking_put_export);
        scb.mdl_getp.connect(mdl_scb_fifo.blocking_get_export);
    endfunction
endclass

