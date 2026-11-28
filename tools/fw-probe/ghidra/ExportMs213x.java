// Ghidra headless post-script for MS213x 8051 firmware images (code without the 0x30 header).
// Disassembles from the interrupt vectors and from LCALL targets found by a byte scan, then
// writes one decompiled C file and one assembly listing to the directory given as argument.
//@category MS213x
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import java.io.*;
import java.util.*;

public class ExportMs213x extends GhidraScript {
    @Override
    public void run() throws Exception {
        String outDir = getScriptArgs().length > 0 ? getScriptArgs()[0] : ".";
        AddressSpace code = currentProgram.getAddressFactory().getDefaultAddressSpace();
        Memory mem = currentProgram.getMemory();
        long size = mem.getBlocks()[0].getSize();

        Set<Long> seeds = new TreeSet<>();
        long[] vectors = {0x00, 0x03, 0x0b, 0x13, 0x1b};
        for (long v : vectors) {
            if ((mem.getByte(code.getAddress(v)) & 0xff) == 0x02) {
                long t = ((mem.getByte(code.getAddress(v + 1)) & 0xff) << 8) | (mem.getByte(code.getAddress(v + 2)) & 0xff);
                seeds.add(t);
            }
        }
        // LCALL (0x12 hi lo) targets referenced at least twice by the byte scan.
        Map<Long, Integer> calls = new HashMap<>();
        for (long a = 0x30; a + 2 < size; a++) {
            if ((mem.getByte(code.getAddress(a)) & 0xff) != 0x12) continue;
            long t = ((mem.getByte(code.getAddress(a + 1)) & 0xff) << 8) | (mem.getByte(code.getAddress(a + 2)) & 0xff);
            if (t >= 0x30 && t < size) calls.merge(t, 1, Integer::sum);
        }
        for (Map.Entry<Long, Integer> e : calls.entrySet()) if (e.getValue() >= 2) seeds.add(e.getKey());
        // Extra seeds (hex, separated by + or comma; cmd.exe splits commas) as the second script argument, e.g. switch-table targets.
        if (getScriptArgs().length > 1) {
            for (String s : getScriptArgs()[1].split("[,+]")) seeds.add(Long.parseLong(s.trim(), 16));
        }

        for (long s : seeds) {
            Address a = code.getAddress(s);
            disassemble(a);
        }
        analyzeChanges(currentProgram);
        for (long s : seeds) {
            Address a = code.getAddress(s);
            if (getInstructionAt(a) != null && getFunctionAt(a) == null) createFunction(a, null);
        }
        analyzeChanges(currentProgram);

        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        int n = 0;
        try (PrintWriter c = new PrintWriter(new FileWriter(new File(outDir, "decompiled.c")));
             PrintWriter s = new PrintWriter(new FileWriter(new File(outDir, "listing.asm")))) {
            while (it.hasNext() && !monitor.isCancelled()) {
                Function f = it.next();
                n++;
                c.printf("// ==== %s @ %s%n", f.getName(), f.getEntryPoint());
                DecompileResults r = di.decompileFunction(f, 60, monitor);
                c.println(r != null && r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// decompile failed");
                s.printf("; ==== %s @ %s%n", f.getName(), f.getEntryPoint());
                for (Instruction ins : currentProgram.getListing().getInstructions(f.getBody(), true)) {
                    s.printf("%s  %s%n", ins.getAddress(), ins);
                }
            }
        }
        println("functions exported: " + n + ", seeds: " + seeds.size());
    }
}
