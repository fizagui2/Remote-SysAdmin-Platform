namespace WindowsAgent.Services;

//keeps every file command specific to the logged in users own profile folder
public static class PathGuard
{
    public static readonly string AllowedRoot = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
    private static readonly string StartupFolder = Environment.GetFolderPath(Environment.SpecialFolder.Startup);

    public static bool IsAllowed(string? path)
    {
        if (string.IsNullOrWhiteSpace(path))
            return false;

        string fullPath;
        string fullRoot;
        try
        {
            fullPath = Path.GetFullPath(path);
            fullRoot = Path.GetFullPath(AllowedRoot);
        }
        catch
        {
            return false;
        }

        var withinRoot = fullPath.Equals(fullRoot, StringComparison.OrdinalIgnoreCase)
            || fullPath.StartsWith(fullRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);

        return withinRoot && !HasReparsePointBetween(fullRoot, fullPath);
    }

    //for create_folder/move_path only - list_directory still uses IsAllowed, so browsing into
    //AppData is unaffected. no write operation may touch the Startup folder, since anything placed there runs at next
    //login, an existing file already on the machine  could otherwise be
    //moved there with no upload needed at all
    public static bool IsAllowedForWrite(string? path)
    {
        if (!IsAllowed(path))
            return false;

        var fullPath = Path.TrimEndingDirectorySeparator(Path.GetFullPath(path!));
        var fullStartup = Path.TrimEndingDirectorySeparator(Path.GetFullPath(StartupFolder));
        var touchesStartup = fullPath.Equals(fullStartup, StringComparison.OrdinalIgnoreCase)
            || fullPath.StartsWith(fullStartup + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);

        // the other direction matters just as much: operating on an ANCESTOR of Startup (e.g.
        // ...\Start Menu\Programs) lets it be renamed or replaced wholesale, carrying the real
        // Startup folder along with it - that's how the check above alone gets bypassed
        var containsStartup = fullStartup.StartsWith(fullPath + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);

        return !touchesStartup && !containsStartup;
    }

    //Path.GetFullPath only resolves ".." segments, not junctions/symlinks, so a reparse point sitting
    //inside the allowed root could otherwise point anywhere on disk.
    //This walks every existing folder from the target up to the root and rejects any of them thats a link
    private static bool HasReparsePointBetween(string root, string target)
    {
        var current = target;

        while (current is not null && current.Length >= root.Length)
        {
            if (Directory.Exists(current) && new DirectoryInfo(current).Attributes.HasFlag(FileAttributes.ReparsePoint))
                return true;

            if (current.Equals(root, StringComparison.OrdinalIgnoreCase))
                break;

            current = Path.GetDirectoryName(current);
        }

        return false;
    }
}
