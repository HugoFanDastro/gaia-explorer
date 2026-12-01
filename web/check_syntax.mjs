import { readdirSync } from "node:fs";
import { join, dirname, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

const root = dirname(fileURLToPath(import.meta.url));

const excludedDirectories = new Set([
    "node_modules",
    ".git"
]);

const files = [];

function scan(directory) {

    for (const entry of readdirSync(directory, {
        withFileTypes: true
    })) {

        const path = join(directory, entry.name);

        if (entry.isDirectory()) {

            if (!excludedDirectories.has(entry.name)) {
                scan(path);
            }

        } else if (
            entry.isFile() &&
            /\.(js|mjs|cjs)$/.test(entry.name)
        ) {

            files.push(path);

        }

    }

}

scan(root);

files.sort();

let failures = 0;

console.log("\n=== CONTROLE SYNTAXIQUE ===\n");

for (const file of files) {

    const result = spawnSync(
        process.execPath,
        ["--check", file],
        { encoding: "utf8" }
    );

    const name = relative(root, file);

    if (result.status === 0 && !result.error) {

        console.log("[OK] " + name);

    } else {

        failures++;

        console.error("[ERREUR] " + name);

        if (result.error) {
            console.error(result.error.message);
        }

        if (result.stderr) {
            console.error(result.stderr);
        }

    }

}

console.log("\nFichiers controles : " + files.length);
console.log("Erreurs syntaxiques : " + failures);

if (files.length === 0 || failures > 0) {

    process.exitCode = 1;

} else {

    console.log("Controle syntaxique reussi.\n");

}