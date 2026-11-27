def fibonacci(n: int) -> int:
    """
    Calculates the nth Fibonacci number using an iterative approach.

    The Fibonacci sequence is defined as:
    F(0) = 0
    F(1) = 1
    F(n) = F(n-1) + F(n-2) for n > 1

    This implementation is highly efficient, with O(n) time complexity
    and O(1) space complexity.

    Args:
        n (int): The index of the Fibonacci number to calculate.
                 Must be a non-negative integer.

    Returns:
        int: The nth Fibonacci number.

    Raises:
        TypeError: If n is not an integer.
        ValueError: If n is a negative integer.
    """
    # --- Error Handling ---
    if not isinstance(n, int):
        raise TypeError("Input must be an integer.")
    if n < 0:
        raise ValueError("Input must be a non-negative integer.")

    # --- Base Cases ---
    if n == 0:
        return 0
    if n == 1:
        return 1

    # --- Iterative Calculation ---
    # Initialize the first two numbers in the sequence
    a, b = 0, 1

    # We've already handled n=0 and n=1, so we loop from 2 up to n.
    # The range(2, n + 1) will execute n-1 times.
    for _ in range(2, n + 1):
        # Calculate the next number in the sequence
        # and update the two previous numbers.
        # a becomes the old b, and b becomes the new sum.
        a, b = b, a + b

    return b

# --- Usage Example ---
if __name__ == "__main__":
    print("--- Calculating Fibonacci Numbers ---")

    # --- Valid Inputs ---
    try:
        print(f"The 0th Fibonacci number is: {fibonacci(0)}")   # Expected: 0
        print(f"The 1st Fibonacci number is: {fibonacci(1)}")   # Expected: 1
        print(f"The 9th Fibonacci number is: {fibonacci(9)}")   # Expected: 34
        print(f"The 20th Fibonacci number is: {fibonacci(20)}") # Expected: 6765
    except (ValueError, TypeError) as e:
        print(f"An unexpected error occurred: {e}")

    print("\n--- Testing Error Handling ---")

    # --- Invalid Input: Negative Number ---
    try:
        fibonacci(-5)
    except ValueError as e:
        print(f"Caught expected error for n=-5: {e}")

    # --- Invalid Input: Non-integer ---
    try:
        fibonacci(9.5)
    except TypeError as e:
        print(f"Caught expected error for n=9.5: {e}")

    # --- Invalid Input: String ---
    try:
        fibonacci("hello")
    except TypeError as e:
        print(f"Caught expected error for n='hello': {e}")