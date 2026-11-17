private import ScalarValues::*;

package ReplacementWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action receiveRequest;
        action validateRequest;
        action rejectRequest;
        action verifyPayment;
        action arrangeShipment;
        action notifyCustomer;

        first start then receiveRequest;
        first receiveRequest then validateRequest;

        decide validityDecision;
        first validateRequest then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else rejectRequest;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then verifyPayment;
        first parallelFork then arrangeShipment;

        join parallelJoin;
        first verifyPayment then parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
