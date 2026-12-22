//==================================================================================================
//
//  Project : Video Verification Platform
//
//  Description
//      Bring-up test: proves the platform compiles, builds and moves traffic through the DUT.
//
//  Additional info
//      Scoreboards and coverage are off, so a reference model still being written cannot fail
//      it; the monitors' own non-empty checks are what keep the pass from being vacuous.
//
//  Author  : TBD9rain
//
//==================================================================================================

class VideoSmokeTest extends VideoBaseTest;

    `uvm_component_utils(VideoSmokeTest)

    function new(string name="VideoSmokeTest", uvm_component parent=null);
        super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
        super.build_phase(phase);

        //  the envs read these while they are built, after this point
        video_cfg.scb_en = 0;
        video_cfg.cov_en = 0;
        video_cfg.fault_inject_en = 0;
    endfunction
endclass
