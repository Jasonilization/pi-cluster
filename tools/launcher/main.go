// Command atlas-setup is the Windows launcher (atlas-setup.exe).
// It finds the repo next to itself, checks for Python/Node, then runs the
// cross-platform setup wizard (tools/atlas_setup.py) with stdio attached,
// so double-clicking the exe opens the same guided installer as install.bat.
//
// Usage:
//
//	atlas-setup.exe                 interactive wizard, pauses at the end
//	atlas-setup.exe --check         print prerequisites found and versions
//	atlas-setup.exe --yes --port 8840   forwarded to the wizard
package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
)

func findRepoRoot() (string, error) {
	candidates := []string{}
	if exe, err := os.Executable(); err == nil {
		dir := filepath.Dir(exe)
		candidates = append(candidates, dir, filepath.Join(dir, ".."), filepath.Join(dir, "..", ".."))
	}
	if cwd, err := os.Getwd(); err == nil {
		candidates = append(candidates, cwd, filepath.Join(cwd, ".."))
	}
	for _, candidate := range candidates {
		abs, err := filepath.Abs(candidate)
		if err != nil {
			continue
		}
		if _, err := os.Stat(filepath.Join(abs, "tools", "atlas_setup.py")); err == nil {
			return abs, nil
		}
	}
	return "", fmt.Errorf("could not find tools/atlas_setup.py next to this launcher; keep atlas-setup.exe in the pi-cluster folder")
}

type pythonCmd struct {
	name string
	args []string // leading args before the script, e.g. -3 for the py launcher
}

func findPython() (pythonCmd, bool) {
	names := []string{"python3", "python", "py"}
	if runtime.GOOS == "windows" {
		names = []string{"py", "python", "python3"}
	}
	for _, name := range names {
		path, err := exec.LookPath(name)
		if err != nil {
			continue
		}
		args := []string{}
		if name == "py" {
			// Verify Python 3 is available through the launcher.
			if out, err := exec.Command(path, "-3", "--version").CombinedOutput(); err != nil || !strings.Contains(string(out), "Python 3") {
				continue
			}
			args = []string{"-3"}
		}
		return pythonCmd{name: path, args: args}, true
	}
	return pythonCmd{}, false
}

func toolVersion(name string, args ...string) string {
	path, err := exec.LookPath(name)
	if err != nil {
		return "MISSING"
	}
	out, err := exec.Command(path, args...).CombinedOutput()
	if err != nil && len(out) == 0 {
		return path
	}
	return path + " (" + strings.TrimSpace(string(out)) + ")"
}

func check() int {
	fmt.Println("ATLAS prerequisites")
	if py, ok := findPython(); ok {
		fmt.Printf("  Python: %s %s\n", py.name, strings.Join(py.args, " "))
	} else {
		fmt.Println("  Python: MISSING - install from https://www.python.org/downloads/")
	}
	fmt.Printf("  Node.js: %s (need >= 18 to build the web UI)\n", toolVersion("node", "--version"))
	fmt.Printf("  npm:     %s\n", toolVersion("npm", "--version"))
	fmt.Printf("  Git:     %s\n", toolVersion("git", "--version"))
	return 0
}

func main() {
	args := os.Args[1:]
	forward := []string{}
	pause := len(args) == 0
	for _, arg := range args {
		if arg == "--check" {
			os.Exit(check())
		}
		forward = append(forward, arg)
	}
	if len(forward) > 0 {
		pause = false
	}
	defer func() {
		if pause {
			fmt.Print("\nPress Enter to close...")
			_, _ = fmt.Scanln()
		}
	}()

	root, err := findRepoRoot()
	if err != nil {
		fmt.Fprintln(os.Stderr, "ATLAS setup:", err)
		os.Exit(1)
	}
	py, ok := findPython()
	if !ok {
		fmt.Fprintln(os.Stderr, "ATLAS setup: Python 3.9+ not found. Install it from https://www.python.org/downloads/ and re-run.")
		if runtime.GOOS == "windows" {
			_ = exec.Command("rundll32", "url.dll,FileProtocolHandler", "https://www.python.org/downloads/").Start()
		}
		os.Exit(1)
	}
	script := filepath.Join(root, "tools", "atlas_setup.py")
	cmdArgs := append(append([]string{}, py.args...), script)
	cmdArgs = append(cmdArgs, forward...)
	cmd := exec.Command(py.name, cmdArgs...)
	cmd.Dir = root
	cmd.Stdin = os.Stdin
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if err := cmd.Run(); err != nil {
		if exitErr, ok := err.(*exec.ExitError); ok {
			os.Exit(exitErr.ExitCode())
		}
		fmt.Fprintln(os.Stderr, "ATLAS setup:", err)
		os.Exit(1)
	}
}
